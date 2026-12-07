# Лабораторна №5 — результати

ПІБ / група / student_id: S06  
Гілка / commit / Pull Request: `lab/05-data-quality`  
Версії Python / PostgreSQL / залежностей: Python 3.14.2 / PostgreSQL 16.15 / psycopg 3.3.8, pytest 9.1.1  
Каталог робочого експорту / contract_version / reference_time: `lab5/runtime/source_01` / `cityflow_v1` / `2026-09-08T08:00:00Z`  
Команди запуску (без паролів):
- `python -m pytest -q tests/lab05`
- `python -m pipeline quality --student S06 --input lab5/runtime/source_01 --reference-time 2026-09-08T08:00:00Z`

## 1. Контрольні тести — лише події з `test_data/S06`

| Сценарій | Очікування | Фактично | Доказ |
|---|---|---|---|
| `normal` | 24 accepted / 0 rejected / 0 duplicate | 24 accepted / 0 rejected / 0 duplicate | `tests/lab05/test_quality.py::test_normal_fixture` (PASS) |
| `mixed` | 23 accepted / 6 rejected / 1 duplicate | 23 accepted / 6 rejected / 1 duplicate | `tests/lab05/test_quality.py::test_mixed_fixture` (PASS) |
| `incomplete` | BLOCKED; публікації немає | `status = BLOCKED` (23 події замість 24) | `tests/lab05/test_quality.py::test_incomplete_fixture_is_blocked` (PASS) |
| Зміна порядку `mixed` | Ті самі кількості та accepted `event_id` | Ідентичні лічильники та набір `event_id` | `tests/lab05/test_quality.py::test_mixed_order_independence` (PASS) |

## 2. Робочий CityFlow — фактичні кількості (`S06`)

| Сутність | input | accepted | rejected | duplicate | Чи збігається баланс? |
|---|---:|---:|---:|---:|---|
| `orders` | 6413 | 6413 | 0 | 0 | Так ($6413 = 6413 + 0 + 0$) |
| `items` | 13834 | 13834 | 0 | 0 | Так ($13834 = 13834 + 0 + 0$) |
| `events` | 4101 | 3527 | 574 | 0 | Так ($4101 = 3527 + 574 + 0$) |

Деталі відхилень у робочому наборі:
- **Q07 (`BROKEN_REFERENCE`)**: 544 події посилаються на `order_id`, відсутні серед прийнятих замовлень.
- **Q08 (`INVALID_EVENT_CONTRACT`)**: 30 подій мають недозволений `event_type` (наприклад, `cancelled`).
- **Q09 (`WARN`, `ORDER_AMOUNT_MISMATCH`)**: 1 замовлення має розбіжність суми $> 0.01$ (попередження не блокує публікацію).

## 3. Публікація та відновлення

| Сценарій | run_id / статус | Стан `validated` до / після | Доказ |
|---|---|---|---|
| Основний запуск | `981e086a-c865-405e-9bd2-94ac33a28b0b` / `WARN` (код 0) | 0 → 6413 orders / 13834 items / 3527 events | Запис у `quality.runs`, `validated.*` оновлено |
| Повтор того самого експорту | `4244731f-4af4-44ac-a084-19725e57b5d4` / `WARN` (код 0) | 6413 / 13834 / 3527 → 6413 / 13834 / 3527 | Ті самі ключі та суми; змінився лише `quality_run_id` |
| Неповний export | `f5a440a2-e7f8-42b3-b976-116fc6809ef5` / `BLOCKED` (код 1) | 6413 / 13834 / 3527 → без змін | Q01 зафіксовано в `quality.runs`, `validated.*` не змінювався |
| Збій перед COMMIT | `f91ff6e3-51a5-47c4-9b23-ca51f55a1af5` / `FAILED` (код 1) | 6413 / 13834 / 3527 → без змін | Транзакцію відкочено; `quality.runs` має `FAILED (RuntimeError)` |
| Повтор після збою | `de7292ba-b069-44f6-afad-290e6f49ec31` / `WARN` (код 0) | 6413 / 13834 / 3527 → 6413 / 13834 / 3527 | Повне відновлення після збою; новий `quality_run_id` |

### Приклад рішення (`quality.row_decisions`) та запису в `quarantine.records`
```json
{
  "source_name": "events",
  "source_row_no": 130,
  "business_key": "S06-EVT000050554",
  "decision": "rejected",
  "reason_codes": ["INVALID_EVENT_CONTRACT"]
}
```
- `source_name`: `events`, `source_row_no`: `130`
- `reason_codes`: `["INVALID_EVENT_CONTRACT"]`
- Первинний фрагмент `payload`: `{"event_id": "S06-EVT000050554", "order_id": "S06-O0006015", "event_type": "cancelled", ...}`

### Звірка сум `validated.orders` за валютами
| Валюта | Кількість замовлень | `SUM(total_amount)` |
|---|---:|---:|
| `EUR` | 26 | `309.55` |
| `UAH` | 6341 | `3840825.75` |
| `USD` | 46 | `773.50` |

### Перевірка свіжості Q10 для двох значень `reference_time`
- Для `2026-09-08T08:00:00Z`: `Q10 failed_count = 0` (дані свіжі).
- Для `2026-10-15T08:00:00Z` (`--dry-run`, `run_id = 8ee40d75-fbab-4d66-ba43-f0ad3790925f`): `Q10 failed_count = 1`, `max_available_at = 2026-09-07T23:39:43+00:00`, `age_days = 37.35` (> 10 днів) → статус `WARN`, дані не переписувались.

## 4. Висновок
Реалізовано контракт якості `contracts/cityflow_v1.json`, рушій класифікації `pipeline/validator.py` та транзакційну публікацію `pipeline/db.py` у PostgreSQL (`quality`, `quarantine`, `validated`). Під час перевірки реальних даних варіанта `S06` виявлено 544 події з неіснуючим посиланням на замовлення (`Q07`), 30 подій із недозволеним типом `cancelled` (`Q08`) та 1 замовлення з розбіжністю суми (`Q09`). Усі тести на фікстурах без БД (`6 passed`) та перевірки ідемпотентності, блокування і відкату транзакції підтвердили надійність конвеєра. Водночас технічна валідація не доводить бізнес-повноти реального потоку подій у майбутніх вікнах або правильності зовнішніх тарифів доставки.

## 5. AI BLACK BOX
Інструмент: Antigravity (Gemini 4 Hydrogen).  
Задача: створення контракту `cityflow_v1.json`, реалізація правил валідації Q01–Q10, CLI `pipeline quality`, транзакційного запису в `validated` та unit-тестів.  
Показовий запит: «Визначити контракт якості... Реалізуйте всі правила Q01–Q10... Зберегти журнал і опублікувати validated».  
Що використано: структурований валідатор із поділом на рівні `BLOCK`/`REJECT`/`DUPLICATE`/`WARN` та однотранзакційне оновлення `validated.*` у `psycopg`.  
Як перевірено й виправлено: виявлено розбіжність ключів у `manifest.json` (`core_customers.json` замість `core_customers` та поле `rows` замість `count`), виправлено `verify_export_manifest`, а також додано представлення `lab04_stg` поверх `stg.lab04_records`; перевірено через `pytest` та 6 реальних запусків CLI.  
Цікавий кейс: при реальному запуску `S06` виявилося 30 подій із `event_type = "cancelled"`, які не входять до 9 дозволених подій контракту, що чітко зафіксовано в `quarantine.records` без зупинки всього пакета.
