# Лабораторна робота 7 · SQL-перетворення та вітрини в dbt

## З чого почати

Скопіюйте всю папку `lab07/` у корінь **власного репозиторію CityFlow** поруч із `lab06/`. Відкрийте `lab07/Laboratorna_7.docx`. Усі команди нижче виконуйте з кореня CityFlow. Якщо гілка або папка для роботи вже є, продовжуйте в ній і порівняйте файли перед копіюванням.

Потрібні Python 3.11, PostgreSQL із клієнтом `psql`, ваша навчальна база та користувач із правами читання джерел і створення схем у цій базі. Початкові дані вже є у виконаних ЛР5–6. Для експерименту потрібно щонайменше три замовлення в `dwh.fact_orders`. Збережіть повні дані свого варіанта й результати попередніх робіт. Генератор та окреме завантаження даних не потрібні.

| Надано в lab07/ | Для чого |
|---|---|
| Laboratorna_7.docx | Послідовність роботи, точні правила обчислення, критерії оцінювання. |
| dbt/ | Каркас проєкту, перелік джерел та зразок профілю підключення. |
| requirements.txt | Версії dbt Core і адаптера PostgreSQL для цього курсу. |
| 07_sandbox_setup.sql | Копія трьох власних замовлень для перевірки змін. |
| 07_apply_increment.sql | Одне виправлення й два додаткові замовлення, одне зі старою датою. |
| 07_check_increment.sql | Кількість рядків, відмінності всіх полів і повтори ключів. |
| results_template.md | Шаблон доказів для docs/lab07/results.md. |

**Ви створюєте** SQL-моделі, перевірки даних, описи й звіт. Каркас не містить розв’язку.

## 1. Підготуйте робочу копію

1. Створіть гілку `git switch -c lab/07-dbt`.
2. Скопіюйте папку `lab07/dbt/` у корінь проєкту як `dbt/`. Усередині нової робочої папки скопіюйте `profiles.yml.example` під назвою `profiles.yml`. Робочий файл проєкту має шлях `dbt/dbt_project.yml`. Далі редагуйте моделі лише в цій робочій копії.
3. Скопіюйте `lab07/results_template.md` у `docs/lab07/results.md`, попередньо створивши каталог призначення.
4. Створіть окреме Python-середовище. У macOS/Linux:

~~~bash
python3.11 -m venv .venv-dbt
source .venv-dbt/bin/activate
~~~

У Windows PowerShell:

~~~powershell
py -3.11 -m venv .venv-dbt
.\.venv-dbt\Scripts\Activate.ps1
~~~

В активованому середовищі на обох платформах:

~~~text
python -m pip install -r lab07/requirements.txt
dbt --version
~~~

## 2. Вкажіть ту саму базу, що в ЛР6

Профіль читає `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD`. Впишіть власні назви бази й користувача та порт навчального PostgreSQL. Якщо працювали через `DATABASE_URL`, перенесіть із нього відповідні частини у ці змінні. Той самий набір змінних використовує `psql`. Приклад для macOS і Linux (bash):

~~~bash
export PGHOST=localhost PGPORT=5432
export PGDATABASE=YOUR_DB PGUSER=YOUR_USER
read -rsp 'Пароль PostgreSQL: ' PGPASSWORD; echo; export PGPASSWORD
~~~

У Windows PowerShell:

~~~powershell
$env:PGHOST='localhost'
$env:PGPORT='5432'
$env:PGDATABASE='YOUR_DB'
$env:PGUSER='YOUR_USER'
$env:PGPASSWORD=[System.Net.NetworkCredential]::new('',(Read-Host 'Пароль PostgreSQL' -AsSecureString)).Password
~~~

Перевірте підключення й джерела:

~~~bash
dbt debug --project-dir dbt --profiles-dir dbt
psql -X -v ON_ERROR_STOP=1 -c "SELECT count(*) AS orders FROM dwh.fact_orders"
psql -X -v ON_ERROR_STOP=1 -c "SELECT count(*) AS items FROM dwh.fact_order_items"
psql -X -v ON_ERROR_STOP=1 -c "SELECT count(*) AS events FROM validated.delivery_events"
~~~

Якщо `psql` не знайдено, додайте каталог `bin` клієнта PostgreSQL до PATH або відкривайте надані SQL-файли по черзі в Query Tool програми pgAdmin у тій самій базі. За відсутності таблиць поверніться до публікації ЛР5 або завантаження ЛР6. Якщо джерела містять нуль рядків, зіставте це з власними результатами перед розрахунком метрик.

## 3. Побудуйте й перевірте моделі

Створіть у `dbt/models/` каталоги `staging/`, `intermediate/`, `marts/`, а у `dbt/` — каталог `tests/`. Вісім назв моделей, ознаку одного рядка і точні метрики наведено у DOCX. Розпочніть зі `stg_orders.sql`.

~~~bash
dbt parse --project-dir dbt --profiles-dir dbt
dbt run --project-dir dbt --profiles-dir dbt --select path:models/staging
~~~

Зіставте кількості та ключі з джерелами. Після написання всіх моделей і тестів:

~~~bash
dbt build --project-dir dbt --profiles-dir dbt
dbt docs generate --project-dir dbt --profiles-dir dbt
~~~

За потреби перегляньте граф командою `dbt docs serve --project-dir dbt --profiles-dir dbt`. Завершіть перегляд клавішами Ctrl+C. Робочі вітрини в PostgreSQL мають назви `analytics.mart_orders_daily` і `analytics.mart_delivery_daily`.

## 4. Проведіть експеримент 3 → 5 → 5

`dev` працює з повним DWH. `--target check` автоматично читає копію замовлень із `lab07_check` і записує моделі в `lab07_check_result`. Знак `+` перед назвою включає попередню модель `stg_orders`. Команди нижче не змінюють факти у `dwh`. Початкова команда SQL заново створює вміст навчальної копії з трьох рядків. Перший збір із `--full-refresh` потрібен і при повторенні досліду з початку.

~~~bash
psql -X -v ON_ERROR_STOP=1 -f lab07/07_sandbox_setup.sql
dbt run --project-dir dbt --profiles-dir dbt --target check --select +int_orders --full-refresh
psql -X -v ON_ERROR_STOP=1 -f lab07/07_check_increment.sql
~~~

Очікуйте `source_rows=target_rows=3`. Ще два результати, відмінності та повтори ключів, мають по нуль рядків.

~~~bash
psql -X -v ON_ERROR_STOP=1 -f lab07/07_apply_increment.sql
dbt run --project-dir dbt --profiles-dir dbt --target check --select +int_orders
psql -X -v ON_ERROR_STOP=1 -f lab07/07_check_increment.sql
~~~

Очікуйте `5/5` і дві порожні вибірки. Покажіть зміну суми на 5, пізній запис із суфіксом `__LAB07_LATE` і другий запис `__LAB07_NEW`. Повторіть попередні три команди без змін. Рядків і далі п’ять. Наприкінці виконайте:

~~~bash
dbt run --project-dir dbt --profiles-dir dbt --target check --select +int_orders --full-refresh
psql -X -v ON_ERROR_STOP=1 -f lab07/07_check_increment.sql
~~~

Збережіть результат `5/5` із нульовими відмінностями й після повної перебудови. Зміни на двох етапах порівнюються з одним і тим самим джерелом. Коди завершення SQL показують, чи виконано запит; кількість рядків із порушеннями перевіряєте за виводом. Для навмисної помилки виконайте окремий сценарій із DOCX після збереження цих доказів.

## 5. Що подати

Pull Request з `dbt/` (моделі, джерела, тести, шаблон профілю), SQL-звірками, `docs/lab07/results.md`, схемою залежностей і PDF-звітом на 3–5 сторінок. У звіті наведіть власні результати й розділ AI BLACK BOX. Додайте до `.gitignore` рядки `.venv-dbt/`, `dbt/profiles.yml`, `dbt/target/`, `dbt/logs/` і `logs/`; не публікуйте облікові дані. Для лабораторної 8 збережіть повний робочий `dbt/` та схеми `dwh`, `validated`, `analytics`.
