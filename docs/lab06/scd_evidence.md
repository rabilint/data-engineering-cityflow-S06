# Докази коректності SCD Type 1 та Type 2 (`S06`)

## 1. SCD Type 1 — приклад товару `S06-P000030` (`product_key = 30`)

| Поле | До delta (`core.products`) | Після delta | Після повтору delta |
|---|---:|---:|---:|
| `unit_price_uah` | `137.62` | `126.94` | `126.94` |
| `is_active` | `true` | `true` | `true` |
| `source_version_at` | `-infinity` | `2026-09-24 19:00:00+03` | `2026-09-24 19:00:00+03` |

- Історичні продажі (`dwh.fact_order_items` для `product_key = 30`, 23 рядки) зберегли первинні ціни (`129.43`–`144.44`), а суми за валютами залишились незмінними.
- Невідомий у DWH `product_id`: `S06-P000324` (зафіксовано як `unmatched`, неповний товар не створювався).

## 2. SCD Type 2 — історія клієнта `S06-C000065`

| `customer_key` | `city` | `valid_from` | `valid_to` | `is_current` |
|---:|---|---|---|---|
| 717 | `Kyiv` | `-infinity` | `2026-09-23 23:00:00+03` | `false` |
| 803 | `Kharkiv` | `2026-09-23 23:00:00+03` | `NULL` | `true` |

### Перевірка трьох часових точок (`sql/lab06/02_temporal_checks.sql`)

| Момент `VALUES` | Очікувана версія | Фактично отримано | Пояснення |
|---|---|---|---|
| `2026-09-23 22:59:59.999999+03` (`updated_at - 1 us`) | Стара (`Kyiv`) | `customer_key = 717` (`Kyiv`, `is_current = f`) | Інтервал `[valid_from, valid_to)` включає момент перед переходом |
| `2026-09-23 23:00:00+03` (`updated_at`) | Нова (`Kharkiv`) | `customer_key = 803` (`Kharkiv`, `is_current = t`) | Верхня межа старої версії виключна (`< valid_to`), а нижня нової включна (`>= valid_from`) |
| `2026-09-24 23:00:00+03` (`updated_at + 1 day`) | Нова (`Kharkiv`) | `customer_key = 803` (`Kharkiv`, `is_current = t`) | Поточна версія активна до `infinity` |
