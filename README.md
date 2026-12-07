# Data Engineering CityFlow Project (S06)

Курс: Методи та технології інженерії даних

## Структура проекту
- `data/raw/` — незмінні сирі дані та raw-архіви запусків (ігноруються в Git)
- `data/sample/` — синтетичні семпли (до 100 рядків)
- `data/lab04_variant/` — вхідні файли варіанта (ігноруються в Git)
- `notebooks/` — дослідження та профілювання
- `src/` — вихідний код (`lab02`, `lab04`)
- `tests/` — модульні тести
- `tools/` — утиліти та локальний API сервер
- `sql/` — DDL та SQL скрипти перевірки
- `docs/` — звіти та документація

---

## Лабораторна робота 4: Надійне отримання даних із файлів і REST API

### 1. Налаштування середовища
Встановіть залежності у віртуальне середовище:
```bash
python -m pip install -r requirements-lab04.txt
```

Створіть файл `.env.lab04` на основі `.env.lab04.example` та вкажіть параметри вашого підключення до PostgreSQL (без коміту секретів у Git):
```env
CITYFLOW_STUDENT_ID=S06
CITYFLOW_API_BASE_URL=http://127.0.0.1:8000
CITYFLOW_API_KEY=<ваш_ключ>
CITYFLOW_VARIANT_DIR=data/lab04_variant
DATABASE_URL=postgresql://<user>:<password>@localhost:5432/<database>
```

### 2. Запуск та перевірка інфраструктури
1. В окремому терміналі запустіть локальний сервер API:
```bash
python tools/lab04/start_api.py
```

2. Перевірте підключення та створіть staging/audit таблиці:
```bash
python src/lab04/main.py check
python src/lab04/main.py init-db
```

### 3. Запуск тестів
Запуск усіх 26 unit-тестів:
```bash
python -m pytest -q tests/lab04
```

### 4. Виконання етапів конвеєра
- Читання файлового пакета з перевіркою маніфесту (SHA-256):
```bash
python src/lab04/main.py file
```

- Отримання подій з API з пагінацією та повторними спробами (Retry/Backoff):
```bash
python src/lab04/main.py api
```

- Перевірка атомарного відкату при збої перед COMMIT:
```bash
python src/lab04/main.py run --fail-before-commit
```

- Перший успішний завантажувальний запуск та перевірка:
```bash
python src/lab04/main.py run
python src/lab04/main.py verify
```

- Повторний запуск для підтвердження ідемпотентності (0 нових вставок):
```bash
python src/lab04/main.py run
python src/lab04/main.py verify
```

Перевірка стану бази даних через SQL:
```sql
-- sql/lab04/01_verify.sql
```

---

## Лабораторна робота 5: Контракт якості даних, Quarantine та публікація

### Версії середовища
- Python `3.14.2`
- PostgreSQL `16.15`
- Залежності: `lab5/lab05/requirements.txt` (`psycopg 3.3.8`, `pytest 9.1.1`)

### Команди запуску (без секретів)
1. Встановіть змінну підключення до БД у терміналі:
   ```powershell
   $env:DATABASE_URL="postgresql://<user>:<password>@localhost:5432/<database>"
   ```
2. Підготовка експорту та схем (`quality`, `quarantine`, `validated`):
   ```bash
   python lab5/lab05/export_sources.py --student S06 --out lab5/runtime/source_01
   python lab5/lab05/inspect_export.py lab5/runtime/source_01
   python lab5/lab05/run_sql.py lab5/lab05/05_schema.sql
   ```
3. Запуск тестів без БД:
   ```bash
   python -m pytest -q tests/lab05
   ```
4. Запуск конвеєра якості та публікації:
   ```bash
   python -m pipeline quality --student S06 --input lab5/runtime/source_01 --reference-time 2026-09-08T08:00:00Z
   ```
   - Додаткові прапорці: `--dry-run` (без запису в БД), `--scope test` (без публікації в `validated`), `--fail-before-commit` (перевірка відкату транзакції).
   - Коди завершення: `0` — `PASS` або `WARN`; `1` — `BLOCKED` або `FAILED`.

