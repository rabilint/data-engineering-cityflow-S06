# Лабораторна робота 7 · Результати

Студент, варіант `S06`, гілка й commit: Майборода М. О., ФЕП-34с, `S06`, гілка `lab7`  
Версії Python, PostgreSQL, dbt Core та dbt-postgres: Python `3.11.18` (`.venv-dbt`), PostgreSQL `16.15`, `dbt-core 1.10.13`, `dbt-postgres 1.10.0`

## 1. Джерела та моделі

| Джерело | Рядків у джерелі | Рядків у staging | Розбіжності ключів |
|---|---:|---:|---:|
| `dwh.fact_orders` | 6 413 | 6 413 (`analytics.stg_orders`) | 0 |
| `dwh.fact_order_items` | 13 834 | 13 834 (`analytics.stg_items`) | 0 |
| `validated.delivery_events` | 3 527 | 3 527 (`analytics.stg_events`) | 0 |

Що означає один рядок у кожній із трьох проміжних моделей:
- `int_orders` — одне прийняте замовлення (`order_id`), інкрементальне оновлення через `delete+insert` за `warehouse_modified_at`.
- `int_items_by_order` — сума кількостей позицій (`known_units`) та кількість рядків позицій на одне замовлення (`order_id`).
- `int_delivery_times` — одна доставка (`delivery_id`) з найранішим `courier_picked_up`, найпізнішим `delivered`, прапорцем `has_valid_duration` та тривалістю `duration_minutes` (`NULL`, якщо пари немає або час некоректний).

Граф залежностей (Lineage):
```mermaid
flowchart LR
    so[dwh.fact_orders] --> stg_o[stg_orders]
    si[dwh.fact_order_items] --> stg_i[stg_items]
    se[validated.delivery_events] --> stg_e[stg_events]
    stg_o --> int_o[int_orders]
    stg_i --> int_i[int_items_by_order]
    stg_e --> int_d[int_delivery_times]
    int_o --> m_o[mart_orders_daily]
    int_i --> m_o
    dm[dwh.dim_merchant] --> m_o
    int_d --> m_d[mart_delivery_daily]
    int_o --> m_d
    dm --> m_d
```

## 2. Чи можна довіряти денним показникам

На наших даних (`S06`) усього у `mart_orders_daily` є `5 325` доставлених замовлень, із яких `348` не мають прийнятих позицій (`orders_without_items = 348`). Оскільки `int_items_by_order` попередньо агрегує позиції до `order_id`, а приєднання робиться через `LEFT JOIN`, суми замовлень не множаться (уникнуто помилки ЛР №3), а замовлення без позицій враховуються з `known_units = 0`.

### Звірка `dwh.fact_orders` / `analytics.mart_orders_daily` / ЛР №3 (`2025-09-01` – `2025-10-01`, `Europe/Kyiv`)

| Місяць / валюта | Джерело: замовлень / сума | Вітрина: замовлень / сума | Різниця | Звірка з ЛР3 (`lab03_cf.v_daily_orders`) |
|---|---|---|---|---|
| 2025-09 / `EUR` | 1 / `7.56` | 1 / `7.56` | 0 / `0.00` | 1 / `7.56` (2 одиниці) — повний збіг |
| 2025-09 / `UAH` | 364 / `216739.33` | 364 / `216739.33` | 0 / `0.00` | 364 / `216739.33` (1 000 одиниць) — повний збіг |
| 2025-09 / `USD` | 2 / `33.59` | 2 / `33.59` | 0 / `0.00` | 2 / `33.59` (9 одиниць) — повний збіг |

### Незалежна звірка одиниць та доставок

| Показник | З незалежного запиту до джерела | Із вітрини | Різниця |
|---|---:|---:|---:|
| `known_units` доставлених замовлень (2025-09) | 1 011 (`2 + 1000 + 9`) | 1 011 | 0 |
| Усі `delivery_id` | 412 | 412 | 0 |
| Доставки з двома придатними часами | 375 | 375 | 0 |
| Доставки з відсутньою або непридатною парою часу | 37 | 37 | 0 |

Приклади доставок:
- Виміряна доставка: `delivery_id = S06-D0006001` (`order_id = S06-O0006001`), `picked_up_at = 2026-09-01 11:36:42+03`, `delivered_at = 2026-09-01 12:13:42+03`, `duration_minutes = 37.00`.
- Невиміряна доставка: `delivery_id = S06-D0006015` (`order_id = S06-O0006015`), `picked_up_at = NULL`, `delivered_at = NULL`, `has_valid_duration = false`, `duration_minutes = NULL`.
- Якщо жодної тривалості у групі виміряти не можна (`measured_count = 0`), то `total_duration_minutes = 0`, а `avg_duration_minutes = NULL` (не `0`).

## 3. Чи збігаються інкремент і повна перебудова (експеримент `3 → 5 → 5`, `--target check`)

| Стан | Джерело / модель (рядки) | Відмінні рядки | Дублікати `order_id` |
|---|---|---:|---:|
| Початкова копія (`07_sandbox_setup.sql` + `--full-refresh`) | `3 / 3` | 0 | 0 |
| Після зміни та двох вставок (`07_apply_increment.sql` + incremental) | `5 / 5` (`INSERT 0 5`) | 0 | 0 |
| Після повторної зміни й запуску (повтор без `--full-refresh`) | `5 / 5` (`INSERT 0 3`) | 0 | 0 |
| Після повної перебудови (`--full-refresh`) | `5 / 5` (`SELECT 5`) | 0 | 0 |

- Виправлене замовлення: `S06-O0000001`, валюта `UAH`, сума до: `176.57`, сума після: `181.57` (+5.00), `warehouse_modified_at = 2026-10-01 13:00:00+03`.
- Запізніле замовлення: `S06-O0000001__LAB07_LATE`, `created_at = 2025-08-31 11:23:42+03`, `warehouse_modified_at = 2026-10-01 13:00:00+03`. Воно було знайдено інкрементальним фільтром, оскільки відбір здійснюється за `warehouse_modified_at >= MAX(warehouse_modified_at)` у `{{ this }}`, а не за `created_at`.
- Друге нове замовлення: `S06-O0000001__LAB07_NEW` (`created_at = 2025-09-02 11:23:42+03`, `warehouse_modified_at = 2026-10-01 13:00:00+03`).
- Обмеження watermark: якщо джерело фізично видаляє рядок або записує зміну заднім числом із `warehouse_modified_at < MAX(warehouse_modified_at)`, інкрементальний фільтр її пропустить — у такому разі потрібна повна перебудова (`--full-refresh`) або окрема таблиця журналу видалень/CDC.

## 4. Чи виявляють тести помилку

- **Негативний тест (`valid_int_orders_currency`):** після `UPDATE lab07_check.fact_orders SET currency='ZZZ'` та `--full-refresh` тест `valid_int_orders_currency` завершився з результатом **`FAIL 1`** (`Got 1 result, configured to fail if != 0`). Після відновлення валюти з `lab07_check.baseline` та перебудови тест повернув **`PASS`**, а `07_check_increment.sql` підтвердив `5/5`, 0 відмінностей і 0 дублікатів.
- **Повний `dbt build` у `dev`:** `Done. PASS=34 WARN=0 ERROR=0 SKIP=0 NO-OP=0 TOTAL=34` (8 моделей: 5 view, 1 incremental, 2 table; 26 data tests).
- **Тести й документація:** [`dbt/models/schema.yml`](../../dbt/models/schema.yml), 5 singular-тестів у [`dbt/tests/`](../../dbt/tests/), згенерована документація `dbt/target/catalog.json` (`dbt docs generate`).

## 5. Відтворення й AI BLACK BOX

### Точні команди відтворення
```powershell
.venv-dbt\Scripts\dbt.exe debug --project-dir dbt --profiles-dir dbt
.venv-dbt\Scripts\dbt.exe build --project-dir dbt --profiles-dir dbt
.venv-dbt\Scripts\dbt.exe docs generate --project-dir dbt --profiles-dir dbt
```

### AI BLACK BOX
Інструмент: Antigravity (Gemini 4 Hydrogen). Задача: налаштування середовища dbt (Python 3.11), написання 8 моделей (`staging`, `intermediate`, `marts`), конфігурація інкрементальної стратегії `delete+insert` та data tests. Показовий запит: проєктування `int_orders.sql` із watermark `warehouse_modified_at >= COALESCE(MAX(warehouse_modified_at), '-infinity'::timestamptz)` та `mart_delivery_daily.sql` з `NULL` для невиміряних доставок. Перевірка та виправлення: виявлено несумісність `dbt-core 1.10.13` (`mashumaro`) з Python 3.14, тому створено `.venv-dbt` на Python 3.11; перевірено на даних `S06` (`34/34 PASS`, звірка з ЛР №3 `0.00` різниці, експеримент `3 → 5 → 5` та негативний тест `FAIL → PASS`).

### Що передається до ЛР №8
Робоча папка `dbt/` у корені репозиторію, шаблон профілю `dbt/profiles.yml.example`, усі 8 моделей та дві повні вітрини `analytics.mart_orders_daily` і `analytics.mart_delivery_daily` у PostgreSQL (`cityflow_db`).
