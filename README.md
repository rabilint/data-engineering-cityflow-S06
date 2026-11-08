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
