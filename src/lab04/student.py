"""Ваші три функції. Дописуйте тут; решта коду — готова інфраструктура.
Порядок: read_file_batch → request_page → fetch_pages.
Контракти функцій та критерії приймання наведені у завданні й tests/lab04/.
"""
import csv
import hashlib
import io
import json
import logging
import time
import zipfile
from pathlib import Path
from typing import Any, Callable
import requests
from support import CSV_COLUMNS, save_response

LOG = logging.getLogger('lab04')


def read_file_batch(package_path: Path, student_id: str) -> dict[str, list[dict[str, str]]]:
    """Поверніть {'orders': [...], 'order_items': [...]}.
    1. Відкрийте ZIP, прочитайте PACKAGE_INFO.json, перевірте student_id.
    2. Перевірте наявність, size_bytes та sha256 ВСІХ записів manifest.
    3. Прочитайте orders.csv і order_items.csv з заголовками CSV_COLUMNS.
    4. Значення лишаються рядками; структурна помилка → ValueError.
    Не змінюйте ZIP, не пропускайте некоректні рядки мовчки.
    """
    if not zipfile.is_zipfile(package_path):
        raise ValueError(f"INVALID_ZIP: {package_path} is not a valid zip archive")

    with zipfile.ZipFile(package_path, 'r') as z:
        namelist = set(z.namelist())
        if 'PACKAGE_INFO.json' not in namelist:
            raise ValueError("MISSING_MANIFEST: PACKAGE_INFO.json not found in archive")

        manifest_raw = z.read('PACKAGE_INFO.json')
        try:
            manifest = json.loads(manifest_raw.decode('utf-8'))
        except Exception as exc:
            raise ValueError(f"INVALID_MANIFEST_JSON: {exc}")

        if manifest.get('student_id') != student_id:
            raise ValueError(f"STUDENT_ID_MISMATCH: Expected {student_id}, got {manifest.get('student_id')}")

        files_list = manifest.get('files')
        if not isinstance(files_list, list):
            raise ValueError("INVALID_MANIFEST: files must be a list")

        manifest_files: dict[str, dict[str, Any]] = {}
        for f in files_list:
            if not isinstance(f, dict) or 'path' not in f or 'size_bytes' not in f or 'sha256' not in f:
                raise ValueError("INVALID_MANIFEST_ENTRY")
            manifest_files[f['path']] = f

        required_sources = ['orders', 'order_items']
        for src in required_sources:
            csv_name = f"{src}.csv"
            if csv_name not in manifest_files:
                raise ValueError(f"MISSING_REQUIRED_FILE_IN_MANIFEST: {csv_name}")

        # Check all files declared in manifest
        for path_name, f_info in manifest_files.items():
            if path_name not in namelist:
                raise ValueError(f"FILE_MISSING_IN_ARCHIVE: {path_name}")
            data_bytes = z.read(path_name)
            if len(data_bytes) != f_info['size_bytes']:
                raise ValueError(f"SIZE_MISMATCH: {path_name} expected {f_info['size_bytes']}, got {len(data_bytes)}")
            actual_sha = hashlib.sha256(data_bytes).hexdigest()
            if actual_sha != f_info['sha256']:
                raise ValueError("INVALID_CHECKSUM")

        # Read orders.csv and order_items.csv
        result: dict[str, list[dict[str, str]]] = {}
        for src in required_sources:
            csv_name = f"{src}.csv"
            expected_cols = CSV_COLUMNS[src]
            raw_csv = z.read(csv_name).decode('utf-8-sig')
            reader = csv.reader(io.StringIO(raw_csv))
            try:
                header = next(reader)
            except StopIteration:
                raise ValueError(f"EMPTY_CSV: {csv_name}")

            if header != expected_cols:
                raise ValueError(f"INVALID_HEADER: {csv_name}")

            rows: list[dict[str, str]] = []
            for row_idx, row in enumerate(reader, start=1):
                if not row:
                    continue
                if len(row) != len(expected_cols):
                    raise ValueError(f"ROW_LENGTH_MISMATCH: {csv_name} row {row_idx}")
                rows.append(dict(zip(expected_cols, row)))
            result[src] = rows

        return result


def request_page(session: requests.Session, url: str, *, params: dict,
                 headers: dict, timeout: tuple[float, float] = (3, 10),
                 max_attempts: int = 4,
                 sleep: Callable[[float], None] = time.sleep) -> requests.Response:
    """Поверніть Response лише для HTTP 200.
    Повторюйте тільки GET: 429, 500, 502, 503, 504, Timeout, ConnectionError.
    Після невдач №1/2/3: sleep(1/2/4). Для 429 врахуйте Retry-After (секунди).
    400/401/403/404/422 та інші постійні помилки — без повтору.
    Після 4 невдалих спроб киньте виняток. JSON тут не розбираємо.
    Обов’язково передавайте timeout й allow_redirects=False.
    sleep передається параметром, тому тести не чекають реальний час.
    """
    last_exception: Exception | None = None

    for attempt in range(1, max_attempts + 1):
        try:
            resp = session.get(
                url,
                params=params,
                headers=headers,
                timeout=timeout,
                allow_redirects=False
            )

            if resp.status_code == 200:
                return resp

            if resp.status_code == 429:
                if attempt == max_attempts:
                    raise requests.HTTPError(
                        f"HTTP 429: Rate limit exceeded (attempt {attempt}/{max_attempts})",
                        response=resp
                    )

                backoff = float(2 ** (attempt - 1))
                retry_after_header = resp.headers.get('Retry-After')
                delay = backoff
                if retry_after_header:
                    try:
                        retry_after = float(retry_after_header)
                        delay = max(delay, retry_after)
                    except ValueError:
                        pass

                if delay > 30:
                    raise RuntimeError(f"RETRY_AFTER_TOO_LONG: {delay}s exceeds 30s")

                LOG.warning("Attempt %d returned 429; sleeping %.1fs", attempt, delay)
                sleep(delay)
                continue

            if resp.status_code in (500, 502, 503, 504):
                if attempt == max_attempts:
                    raise requests.HTTPError(
                        f"HTTP {resp.status_code}: Server error (attempt {attempt}/{max_attempts})",
                        response=resp
                    )
                backoff = float(2 ** (attempt - 1))
                LOG.warning("Attempt %d returned %d; sleeping %.1fs", attempt, resp.status_code, backoff)
                sleep(backoff)
                continue

            # Non-retryable codes (400, 401, 403, 404, 422, redirects 3xx, etc.)
            resp.raise_for_status()
            raise requests.HTTPError(f"Unexpected status code HTTP {resp.status_code}", response=resp)

        except requests.exceptions.SSLError:
            raise
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as exc:
            last_exception = exc
            if attempt == max_attempts:
                raise
            backoff = float(2 ** (attempt - 1))
            LOG.warning("Attempt %d encountered %s; sleeping %.1fs", attempt, type(exc).__name__, backoff)
            sleep(backoff)
            continue

    if last_exception is not None:
        raise last_exception
    raise RuntimeError("MAX_ATTEMPTS_EXCEEDED")


def fetch_pages(session: requests.Session, base_url: str, api_key: str,
                student_id: str, params: dict, raw_dir: Path,
                request_fn: Callable | None = None) -> dict[str, Any]:
    """Поверніть {'events': [...], 'page_count': int, 'total_count': int}.
    Використайте request_fn (або request_page) для кожної сторінки.
    Збережіть успішну відповідь через save_response ДО розбору JSON.
    next_cursor — непрозоре значення; завершуємо лише на null.
    Перевірте student_id, count, стабільний total_count, повтор курсора,
    структуру data, суму count. На цьому етапі НЕ прибирайте дублікати.
    Усі поля події збережіть. Жодного запису в PostgreSQL у цій функції.
    """
    request_fn = request_fn or request_page
    url = f"{base_url.rstrip('/')}/api/v1/delivery-events"
    headers = {'X-API-Key': api_key}

    current_params = dict(params)
    cursor = None
    seen_cursors: set[str] = set()

    all_events: list[dict[str, Any]] = []
    page_no = 0
    expected_total_count: int | None = None

    while True:
        page_no += 1
        if page_no > 10000:
            raise ValueError("PAGE_LIMIT_EXCEEDED: Exceeded 10000 pages")

        req_params = dict(current_params)
        if cursor is not None:
            req_params['cursor'] = cursor

        resp = request_fn(session, url, params=req_params, headers=headers)

        # Save response BEFORE parsing JSON
        save_response(resp, raw_dir, page_no, req_params)

        payload = resp.json()
        if not isinstance(payload, dict):
            raise ValueError("INVALID_PAYLOAD: Root must be a dict")

        # 1. Identity and version
        if payload.get('student_id') != student_id:
            raise ValueError(f"INVALID_STUDENT_ID: Expected {student_id}, got {payload.get('student_id')}")
        if payload.get('schema_version') not in (1, 2):
            raise ValueError(f"INVALID_SCHEMA_VERSION: {payload.get('schema_version')}")

        # 2. Structure of data
        data = payload.get('data')
        if not isinstance(data, list):
            raise ValueError("INVALID_DATA: data must be a list")
        for item in data:
            if not isinstance(item, dict):
                raise ValueError("INVALID_EVENT: Event must be an object")
            eid = item.get('event_id')
            if not isinstance(eid, str) or not eid.strip():
                raise ValueError("INVALID_EVENT_ID: Missing or empty event_id")

        # 3. Page count
        count = payload.get('count')
        if not isinstance(count, int) or count < 0 or count != len(data):
            raise ValueError(f"INVALID_COUNT: count={count}, len(data)={len(data)}")

        # 4. Total count
        total_count = payload.get('total_count')
        if not isinstance(total_count, int) or total_count < 0:
            raise ValueError(f"INVALID_TOTAL_COUNT: {total_count}")
        if expected_total_count is None:
            expected_total_count = total_count
        elif total_count != expected_total_count:
            raise ValueError(f"INCONSISTENT_TOTAL_COUNT: Initial {expected_total_count}, current {total_count}")

        # 5. Add data to overall list without deduplication
        all_events.extend(data)

        # 6. Cursor / Continuation
        next_cursor = payload.get('next_cursor')
        if next_cursor is None:
            break

        if not isinstance(next_cursor, str) or not next_cursor.strip():
            raise ValueError("INVALID_NEXT_CURSOR: Must be None or non-empty string")

        if next_cursor in seen_cursors:
            raise ValueError(f"REPEATED_CURSOR: {next_cursor}")
        seen_cursors.add(next_cursor)
        cursor = next_cursor

    # 7. Final validation: total received count must equal total_count
    if len(all_events) != expected_total_count:
        raise ValueError(f"TOTAL_COUNT_MISMATCH: Received {len(all_events)}, expected {expected_total_count}")

    return {
        'events': all_events,
        'page_count': page_no,
        'total_count': expected_total_count
    }
