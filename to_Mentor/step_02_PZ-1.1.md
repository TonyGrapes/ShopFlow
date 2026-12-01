# ПЗ-1.1 — Интерфейс платёжного шлюза + эмулятор + фабрика по env

## Статус

ГОТОВО (ожидает «АПРУВ» на следующую подзадачу). Push не выполнялся.

## Цель

Убрать жёстко вшитый mock-путь из `payment_service.py`, введя абстракцию
`PaymentGateway`. При пустых ключах работает эмулятор; в ПЗ-1.2 добавляется
`YooKassaGateway` без правок сервисов и API.

## Что сделано

1. **`payment_gateway.py`** — `GatewayStatus` (PENDING/SUCCEEDED/CANCELED,
   провайдерский, не доменный `PaymentStatus`), dataclass `GatewayPayment`
   (`external_id`, `status`, `amount`, `currency`, `confirmation_url`,
   `paid_at`), ABC `PaymentGateway` с `create_payment` / `get_payment`.
2. **`emulator_gateway.py`** — `EmulatorGateway`: in-memory, сеть не ходит,
   `create_payment` → `SUCCEEDED`, идемпотентность по `idempotence_key`,
   `get_payment` → `SUCCEEDED` для любого id.
3. **`payment_factory.py`** — `build_payment_gateway(settings)` и кэшированный
   `get_payment_gateway()`:
   - `""`/`"emulator"` → `EmulatorGateway`;
   - `"yookassa"` без ключей → `RuntimeError` (fail-fast);
   - `"yookassa"` с ключами → `NotImplementedError` (реализация в ПЗ-1.2);
   - неизвестное значение → `RuntimeError`.
4. **`config.py`** — новые поля `PAYMENT_GATEWAY`, `YOOKASSA_SHOP_ID`,
   `YOOKASSA_SECRET_KEY`, `YOOKASSA_RETURN_URL`, `YOOKASSA_API_URL`,
   `WEBHOOK_SECRET` с пустыми/безопасными дефолтами.
5. **`payment_service.process_payment`**:
   - принимает `gateway: PaymentGateway | None` (по умолчанию — фабрика);
   - `idempotence_key` = клиентский `external_id` или новый uuid4;
   - `Payment.external_id` = `external_id` из ответа шлюза;
   - маппинг: SUCCEEDED → `COMPLETED` + `order → PAID` (атомарно),
     PENDING → `PENDING`, CANCELED → `FAILED` (order остаётся PENDING);
   - исключение шлюза → `Payment(FAILED)`, order PENDING.
6. **`pyproject.toml` + `uv.lock`** — `httpx` перенесён из dev в runtime
   (понадобится для ПЗ-1.2).
7. **`.env.example` + `docker-compose.yml`** — новые переменные с пустыми
   плейсхолдерами.
8. **Тесты** — новый `test_payment_gateway.py`; обновлены существующие
   `test_payment_service.py` и `test_orders_api.py` под новый контракт
   (`external_id` теперь генерирует шлюз).

## Изменённые файлы

Новые:
- `backend/app/services/payment_gateway.py`
- `backend/app/services/emulator_gateway.py`
- `backend/app/services/payment_factory.py`
- `backend/tests/test_payment_gateway.py`
- `to_Mentor/step_02_PZ-1.1.md`

Изменённые:
- `backend/app/services/payment_service.py`
- `backend/app/core/config.py`
- `backend/pyproject.toml`
- `backend/uv.lock`
- `backend/tests/test_payment_service.py`
- `backend/tests/test_orders_api.py`
- `.env.example`
- `docker-compose.yml`

## Тесты

```
docker compose up -d --wait
# все сервисы healthy

cd backend && uv run pytest tests/ -qv --tb=short
# 629 passed, coverage 80.88% (fail_under=80)

cd frontend && npm run test && npm run build
# 531 passed (51 файл); tsc -b + vite build — ok
```

Smoke:
```
bash order_smoke.sh   → ✅ PASSED
bash refund_smoke.sh  → ✅ PASSED
bash promo_smoke.sh   → ❌ упал на строке 292 (см. «Отклонения»)
```

## Коммит

Сообщение: `feat(payments): add PaymentGateway interface and emulator`
Хеш: указан в финальном сообщении / `git log -1`.

## Отклонения от плана ментора и обоснования

1. **Отчёт положен в `to_Mentor/`**, как явно требует шаг 8 этого промпта,
   хотя общее правило 9 говорит «в корне». Следую конкретному указанию
   подзадачи.
2. **Обновлены существующие тесты** (`test_payment_service.py`,
   `test_orders_api.py`): они проверяли `Payment.external_id == <клиентский>`,
   а по новому контракту поле берётся из ответа шлюза. Без правки тестов
   невозможен переход на абстракцию.
3. **`docker-compose.prod.yml` не менялся**: backend в prod наследует
   `environment` из базового `docker-compose.yml`, отдельного блока нет —
   дублировать переменные не нужно.
4. **`promo_smoke.sh` падает на pre-existing баге скрипта**: строка 292
   читает `jq -r .detail.reason`, но API кладёт `reason` на верхний уровень
   (`{"detail": "...", "code": "invalid_promo", "reason": "max_uses_exceeded"}`).
   Скрипт просили не менять; ошибка не связана с платежами (подтверждено:
   строка пришла из коммита `fe59ac8 added smoke_tests`).
5. **Дополнительно** покрыты ветки PENDING/CANCELED маппинга и
   `yookassa` с ключами → `NotImplementedError`, сверх минимального списка
   из шага 7.

## Готово к пушу / Блокеры

- Готово к пушу: да (push не выполнялся).
- Блокеры: нет. Единственный красный пункт — pre-existing баг
  `promo_smoke.sh`, требует отдельного решения ментора (чинить скрипт или
  считать проверку недействительной).
