# Лабораторна №6 — результати

Студент / варіант: Майборода М. О. / ФЕП-34с / `S06`  
Гілка / commit: `lab6`  
Версії Python і PostgreSQL: Python `3.14.2` / PostgreSQL `16.15` (`psycopg 3.3.8`, `pytest 9.1.1`)  
Навчальна БД (без пароля): `cityflow_db` (`localhost:5432`)

## 1. Модель

Опис: [`docs/lab06/model.md`](model.md) (з Mermaid ERD).

| Таблиця | Що представляє один рядок | Ключ |
|---|---|---|
| `dim_customer` | Історична версія клієнта (SCD Type 2 за `city`, `[valid_from, valid_to)`) | PK: `customer_key` (surrogate), BK: `customer_id` |
| `dim_merchant` | Один заклад-партнер | PK: `merchant_key` (surrogate), BK: `merchant_id` |
| `dim_product` | Один товар із поточною ціною та статусом (SCD Type 1) | PK: `product_key` (surrogate), BK: `product_id` |
| `dim_date` | Один календарний день у `Europe/Kyiv` | PK: `date_key` |
| `fact_orders` | Одне прийняте замовлення (`validated.orders`) | PK: `order_id` |
| `fact_order_items` | Одна позиція прийнятого замовлення (`validated.order_items`) | PK: `order_item_id` |

Початкова версія `dim_customer` отримує `valid_from = '-infinity'`, `valid_to = NULL`, `is_current = true`: це навчальне припущення, оскільки доступний snapshot `core.customers` не містить попередньої історії змін адреси. Дата `date_key` визначається за часовою зоною `Europe/Kyiv` (`(created_at AT TIME ZONE 'Europe/Kyiv')::date`).

## 2. Звірка початкового завантаження

| Перевірка | Джерело (`validated`) | DWH (`dwh`) | Різниця / висновок |
|---|---:|---:|---|
| Кількість замовлень | 6 413 | 6 413 | 0 (повний збіг) |
| Кількість позицій | 13 834 | 13 834 | 0 (повний збіг) |
| Ключі замовлень: обидва напрями `EXCEPT ALL` | 0 | 0 | 0 розбіжностей |
| Ключі позицій: обидва напрями `EXCEPT ALL` | 0 | 0 | 0 розбіжностей |

### Звірка `SUM(total_amount)` (`validated.orders` vs `dwh.fact_orders`):
| Валюта | `SUM(total_amount)` у `validated.orders` | У `dwh.fact_orders` | Різниця |
|---|---:|---:|---:|
| `EUR` | `309.55` | `309.55` | `0.00` |
| `UAH` | `3840825.75` | `3840825.75` | `0.00` |
| `USD` | `773.50` | `773.50` | `0.00` |

### Звірка `SUM(line_total)` (`validated.order_items` vs `dwh.fact_order_items`):
| Валюта | `SUM(line_total)` у `validated.order_items` | У `dwh.fact_order_items` | Різниця |
|---|---:|---:|---:|
| `EUR` | `251.62` | `251.62` | `0.00` |
| `UAH` | `3152245.13` | `3152245.13` | `0.00` |
| `USD` | `631.55` | `631.55` | `0.00` |

## 3. Type 1: товар

Власний `product_id`: `S06-P000030`; `product_key` до / після: `30` / `30` (surrogate key збережено).

| Поле | До (`core.products`) | Після delta | Після повтору |
|---|---|---|---|
| `unit_price_uah` | `137.62` | `126.94` | `126.94` |
| `is_active` | `true` | `true` | `true` |
| `source_version_at` | `-infinity` | `2026-09-24 19:00:00+03` | `2026-09-24 19:00:00+03` |

- Історичні `unit_price` / `line_total` у `dwh.fact_order_items` для `product_key = 30` (23 рядки, ціни `129.43`–`144.44`) залишилися без змін.
- Невідомий у DWH товар із `products_delta.csv`: `S06-P000324` (`unmatched = 1`) — пропущено без створення неповного запису.

## 4. Type 2: клієнт

Власний `customer_id` зі зміненим містом: `S06-C000065` (з `18` рядків `customers_delta.csv`: `7` нових версій, `11` без зміни міста, `0` невідомих).

| `customer_key` | `city` | `valid_from` | `valid_to` | `is_current` |
|---:|---|---|---|---|
| 717 | `Kyiv` | `-infinity` | `2026-09-23 23:00:00+03` | `false` |
| 803 | `Kharkiv` | `2026-09-23 23:00:00+03` | `NULL` | `true` |

| Момент `SELECT` із `VALUES` | Очікувана версія | Фактично | Пояснення |
|---|---|---|---|
| `updated_at − 1 мікросекунда` | Стара | `customer_key = 717` (`Kyiv`) | Входить у `[valid_from, valid_to)` старої версії |
| `updated_at` (`2026-09-23 23:00:00+03`) | Нова | `customer_key = 803` (`Kharkiv`) | Напіввідкритий інтервал: `< valid_to` виключає межу для старої, `>= valid_from` включає для нової |
| Пізніше `updated_at` (`+1 day`) | Нова | `customer_key = 803` (`Kharkiv`) | Поточна активна версія (`valid_to IS NULL`) |

## 5. Повторний запуск

| Стан | Кількість фактів (`orders` / `items`) | Суми за валютами | Версії клієнтів | Відповідність ключів / `warehouse_modified_at` |
|---|---:|---|---:|---|
| Після початкового завантаження | `6413` / `13834` | `309.55` / `3840825.75` / `773.50` | 799 | Усі ключі 1:1; `warehouse_modified_at` зафіксовано (`13:23:39`) |
| Після delta | `6413` / `13834` | Ті самі (без змін) | 806 (799 current) | `29` товарів оновлено (Type 1), `7` нових SCD2-версій |
| Після повтору тієї самої delta | `6413` / `13834` | Ті самі | 806 (799 current) | `updated = 0`, `new_versions = 0`, `idempotent_repeat = 7` |
| Після повтору початкового завантаження | `6413` / `13834` | Ті самі | 806 (799 current) | `inserted = 0`, `upserted = 0`; `warehouse_modified_at` на незмінних фактах (`S06-O0000001..3`) лишилось `13:23:39` |

## 6. Тести та SQL-перевірки

| Перевірка `06_check_scd.sql` | Кількість повернутих рядків | Висновок |
|---|---:|---|
| Одна поточна версія на клієнта | 0 | PASS |
| Немає перетину інтервалів | 0 | PASS |
| Fact order належить часовому інтервалу своєї версії | 0 | PASS |

- Власні тести: `python -m pytest -q tests/lab06` → `5 passed in 0.20s` (`parse_ts`, `parse_bool`, `normalize_city`, `to_kyiv_date`, напіввідкриті інтервали `[valid_from, valid_to)`).
- Виправлена помилка під час розробки: при читанні `-infinity` з PostgreSQL `psycopg` 3 викидав `DataError: timestamp too small (before year 1): '-infinity'` — виправлено через `NULLIF(..., '-infinity'::timestamptz)` у SQL-запитах.

## 7. Відтворення

```powershell
$env:DATABASE_URL="postgresql://<user>:<password>@localhost:5432/<db_name>"
python lab06/run_sql.py lab06/06_schema.sql
python -m pipeline warehouse --student S06
python -m pipeline warehouse --student S06 --changes lab06/changes/S06
python -m pipeline warehouse --student S06 --changes lab06/changes/S06
python -m pipeline warehouse --student S06
python lab06/run_sql.py lab06/06_check_scd.sql
python -m pytest -q tests/lab06
```
Файли змін варіанта: `lab06/changes/S06/`.

## 8. AI BLACK BOX

Інструмент: Antigravity (Gemini 4 Hydrogen). Задача: реалізація `pipeline/warehouse.py` (baseline UPSERT, SCD Type 1 для `dim_product`, SCD Type 2 для `dim_customer`), SQL-звірок та тестів. Показовий запит: проєктування ідемпотентного UPSERT з `IS DISTINCT FROM` для `warehouse_modified_at` та напіввідкритих інтервалів `[valid_from, valid_to)`. Використана відповідь: структура транзакційного оновлення вимірів та перевірка 1:1 відповідності версій клієнтів. Перевірка та виправлення: виправлено помилку `psycopg` при читанні `-infinity` через `NULLIF`, перевірено через `06_check_scd.sql` (0 рядків у всіх трьох запитах), `01_reconcile.sql`, `02_temporal_checks.sql` (3 точки `VALUES`) та `pytest` (5 passed). Історичні ціни у `fact_order_items` не перераховувались (збережено вихідні `unit_price`/`line_total`). Цікавий кейс для групи: при читанні `'-infinity'::timestamptz` із PostgreSQL драйвер `psycopg 3` падає з `DataError`, бо `datetime` у Python не підтримує рік до 1 н.е.

## 9. Висновок

Побудовано аналітичну зіркоподібну модель `dwh` (4 виміри, 2 таблиці фактів) із підтримкою SCD Type 1, SCD Type 2 та ідемпотентного повторного запуску. Підтверджено повну точність ключів (`EXCEPT ALL` = 0) і сум за валютами, незмінність історичних продажів при зміні прайсу та збереження `warehouse_modified_at` на незмінних фактах. Припущення: початкова версія міст клієнтів діє з `-infinity`. Готові таблиці `dwh.*` передаються як джерело для аналітичних перетворень у ЛР №7.
