# Лабораторна №5 — почніть тут

**Повне завдання — `Laboratorna_5.docx`.** Цей архів містить лише роздавальні матеріали ЛР5. Правила Q01–Q10, оцінювання й результати роботи не змінені; готового розв’язку тут немає.

## 1. Розпакуйте та відкрийте свій проєкт

Скопіюйте **папку `lab05/` цілком** у корінь власного CityFlow-репозиторію, поруч із `lab04/`. Не перейменовуйте папку та не створюйте новий репозиторій. Якщо `lab05/` уже є, порівняйте файли й збережіть власні зміни перед копіюванням.

**Усі команди виконуйте з кореня CityFlow, не з папки `lab05/`.** Активуйте наявне Python-середовище.

Потрібні результати ЛР №2 і №4: п’ять таблиць `core` та `lab04_stg.orders` / `lab04_stg.delivery_events` із 8 замовленнями й 24 унікальними подіями вашого SXX. Якщо їх немає, спочатку завершіть попередні роботи. Генератор запускати не потрібно.

## 2. Для чого надані файли

| Матеріал | Ваші дії |
|---|---|
| `Laboratorna_5.docx` | Прочитати й виконати завдання. |
| `export_sources.py`, `inspect_export.py` | Запустити готові скрипти для експорту та перевірки його файлів. |
| `run_sql.py`, `05_schema.sql` | Створити таблиці результату. Ці файли вже готові. |
| `requirements.txt` | Установити залежності командою нижче. |
| `test_data/SXX/` | Використати свій варіант у власних тестах. Інші SXX не потрібні. |
| `results_template.md` | Скопіювати як `docs/lab05/results.md` і заповнити. |

## 3. Запустіть підготовку

```bash
git switch -c lab/05-data-quality
python -m pip install -r lab05/requirements.txt
```

Задайте `DATABASE_URL` вашої навчальної БД у терміналі. Приклади нижче містять **лише заповнювачі**; `USER`, `PASSWORD`, `DB_NAME` замініть своїми значеннями. Сам файл `.env` helpers не читають.

```bash
# macOS / Linux:
export DATABASE_URL='postgresql://USER:PASSWORD@localhost:5432/DB_NAME'
```
```powershell
# Windows PowerShell — замість попередньої команди:
$env:DATABASE_URL='postgresql://USER:PASSWORD@localhost:5432/DB_NAME'
```

У командах замініть **S03 на свій SXX**:

```bash
python lab05/export_sources.py --student S03 --out runtime/source_01
python lab05/inspect_export.py runtime/source_01
python lab05/run_sql.py lab05/05_schema.sql
```

Очікуйте `manifest.json` і сім JSON-файлів, повідомлення `checksum OK` та створені таблиці `quality`, `quarantine`, `validated`. Це **підготовка, а не виконана валідація**. Для повторного експорту задайте новий каталог, наприклад `runtime/source_02`.

## 4. Виконайте власну частину

За DOCX створіть `contracts/`, пакет `pipeline/`, тести `tests/lab05/` та звіт `docs/lab05/` у корені репозиторію. Реалізуйте правила, журнал, quarantine і транзакційну публікацію.

Після написання свого коду й тестів:

```bash
python -m pytest -q tests/lab05
python -m pipeline quality --student S03 --input runtime/source_01 --reference-time 2026-09-08T08:00:00Z
```

**Тестів і команди `pipeline quality` немає серед готових helpers — їх пишете ви.** Помилка «No module named pipeline» до реалізації не означає, що загублено файл архіву.

## 5. Не змішуйте робочі та тестові дані

`runtime/source_01/` — ваші робочі дані з БД. `lab05/test_data/SXX/` — окремі контрольні копії; їх не публікують у `validated`. У кожному тестовому вході є 8 замовлень для перевірки посилань; лічильники нижче стосуються **подій**:

| Файл | Очікуваний результат |
|---|---|
| `normal.json` | 24 accepted, 0 rejected, 0 duplicate. |
| `mixed.json` | 23 accepted, 6 rejected, 1 duplicate з 30 входів. |
| `incomplete.json` | 23 події замість 24: BLOCKED, без публікації. |
| `expected.json` | Відкриті очікування для тестів, не готовий результат алгоритму. |

Ці числа не є очікуванням для всього вашого `core`. Не змінюйте `core`, `lab04_stg` та результати ЛР3.

## Подання

Подайте Pull Request, код, контракт, SQL, тести, `docs/lab05/results.md` і PDF-звіт на 3–5 сторінок з AI BLACK BOX. Малі тестові JSON та helpers можна додати у Git. Великі експорти `runtime/`, raw, `.env`, `config.local.json`, `.venv` і дампи — не можна; доповніть наявний `.gitignore`, не замінюючи його.
