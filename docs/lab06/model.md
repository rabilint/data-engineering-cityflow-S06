# Аналітична модель сховища CityFlow (`dwh`)

## 1. Рівень деталізації (Grain) таблиць

| Таблиця | Що представляє один рядок (Grain) | Ключі |
|---|---|---|
| `dwh.dim_customer` | Одна історична версія клієнта (SCD Type 2 за зміною `city`) з напіввідкритим інтервалом `[valid_from, valid_to)` | PK: `customer_key` (surrogate); BK: `customer_id` |
| `dwh.dim_merchant` | Один унікальний заклад-партнер CityFlow | PK: `merchant_key` (surrogate); BK: `merchant_id` |
| `dwh.dim_product` | Один товар у каталозі з поточними описовими атрибутами (SCD Type 1 за `unit_price_uah`, `is_active`) | PK: `product_key` (surrogate); BK: `product_id` |
| `dwh.dim_date` | Один календарний день (за часовою зоною `Europe/Kyiv`) у повному діапазоні прийнятих замовлень | PK: `date_key` (`date`) |
| `dwh.fact_orders` | Одне прийняте замовлення (`validated.orders`) із зафіксованими сумами та посиланням на історичну версію клієнта | PK: `order_id`; FK: `customer_key`, `merchant_key`, `date_key` |
| `dwh.fact_order_items` | Одна позиція прийнятого замовлення (`validated.order_items`) із зафіксованими на момент замовлення `unit_price`, `quantity`, `line_total` | PK: `order_item_id`; FK: `order_id`, `customer_key`, `merchant_key`, `product_key`, `date_key` |

## 2. Ключові правила та припущення

1. **Часова зона:** `date_key = (created_at AT TIME ZONE 'Europe/Kyiv')::date` (дата створення замовлення). Для позицій `fact_order_items` використовується `date_key` батьківського замовлення.
2. **Початкова версія SCD Type 2:** Початковий snapshot із `core.customers` завантажується з `valid_from = '-infinity'`, `valid_to = NULL`, `is_current = true`. Це навчальне припущення, оскільки в початковому джерелі відсутня історія попередніх переїздів клієнта.
3. **SCD Type 1 для товарів:** Оновлення `unit_price_uah` та `is_active` у `dim_product` перезаписує поточний рядок (зберігаючи `product_key`) лише коли `updated_at > source_version_at`. Історичні значення `unit_price` та `line_total` у `fact_order_items` **не перераховуються**.
4. **Замовлення без позицій:** Залишаються у `fact_orders` без створення фіктивних рядків із `quantity = 0`.
5. **Технічна мітка `warehouse_modified_at`:** Оновлюється лише при першій вставці факту або при реальній зміні бізнес-полів чи сурогатних ключів (`IS DISTINCT FROM`).

## 3. ERD-діаграма

```mermaid
erDiagram
    dim_customer ||--o{ fact_orders : "customer_key"
    dim_merchant ||--o{ fact_orders : "merchant_key"
    dim_date ||--o{ fact_orders : "date_key"
    fact_orders ||--o{ fact_order_items : "order_id"
    dim_customer ||--o{ fact_order_items : "customer_key"
    dim_merchant ||--o{ fact_order_items : "merchant_key"
    dim_product ||--o{ fact_order_items : "product_key"
    dim_date ||--o{ fact_order_items : "date_key"
```
