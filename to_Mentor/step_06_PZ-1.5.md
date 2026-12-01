# PZ-1.5 - POST /api/v1/webhooks/payment: allowlist, verification, idempotency

## Status

DONE (waiting for "APRUV" before the next subtask). Push was not performed.

## Goal

Safely accept YooKassa notifications and move `Payment PENDING -> COMPLETED`
and `Order PENDING -> PAID` without trusting the event body: IP allowlist,
authoritative `gateway.get_payment()`, idempotent event storage, and an atomic
locked transition.

## What was done

1. **Config (`app/core/config.py`)**:
   - `YOOKASSA_WEBHOOK_IPS: Annotated[list[str], NoDecode]` (default `[]`).
     A `mode="before"` validator accepts empty values, CSV
     (`"1.2.3.4, 5.6.7.8"`) and JSON lists. `NoDecode` is required because
     pydantic-settings would otherwise JSON-decode the env value and reject the
     empty placeholder / CSV form.
   - `ENABLE_DEV_PAYMENTS: bool = False`.
   - `WEBHOOK_SECRET` and `ENVIRONMENT` already existed.
2. **`.env.example` / `docker-compose.yml`**: added
   `YOOKASSA_WEBHOOK_IPS=` and `ENABLE_DEV_PAYMENTS=false` placeholders and
   passed them into the backend container.
3. **`app/services/webhook_service.py`**:
   - `handle_payment_event(db, event) -> (status, Payment | None)`.
   - Builds `event_key = "{event}:{object.id}:{object.status}"` and inserts into
     `payment_events` with `ON CONFLICT (provider, event_key) DO NOTHING`
     via PostgreSQL `insert().on_conflict_do_nothing(...).returning(id)`.
     No returned id => `"duplicate"`.
   - Looks up `Payment` by `external_id == object.id`; missing =>
     `"payment_not_found"` (event stays `received`).
   - Authoritative check: `get_payment_gateway().get_payment(object_id)` must
     return `SUCCEEDED`, the same amount and currency, and the event must be
     `payment.succeeded`. Otherwise `"mismatch"`, event status `error`.
   - Atomic transition: `SELECT ... FOR UPDATE` on `Payment`, then on `Order`.
     Already `COMPLETED` => `"already_completed"` (event `skipped`).
     Otherwise `Payment -> COMPLETED` (+ `paid_at`), `Order -> PAID` when it was
     `PENDING`, event `processed` + `processed_at`, then `flush()`.
   - `commit` remains the responsibility of `get_db`.
4. **`app/api/v1/endpoints/webhooks.py`**:
   - `POST /webhooks/payment`, no auth.
   - IP allowlist is enforced only when `PAYMENT_GATEWAY == "yookassa"` and
     `YOOKASSA_WEBHOOK_IPS` is non-empty; uses `request.client.host` and does
     not trust `X-Forwarded-For`.
   - In `ENVIRONMENT=dev` or emulator mode, an optional
     `X-ShopFlow-Signature` HMAC-SHA256 (raw body + `WEBHOOK_SECRET`) is
     verified only when the secret is configured.
   - Calls the service and returns `{"status": result}` with HTTP 200.
5. **`app/api/v1/endpoints/dev_payments.py`**:
   - `POST /dev/orders/{order_public_id}/simulate-payment`, available only when
     `ENVIRONMENT=dev` and `ENABLE_DEV_PAYMENTS=true` (otherwise 404).
   - Finds the latest PENDING payment with a non-null `external_id`, builds the
     `payment.succeeded` event and calls the same service, then returns a
     `303 RedirectResponse` to `/orders/{order_public_id}`.
6. **`app/main.py`**: registered `webhooks.router` and `dev_payments.router`
   under `/api/v1`.
7. **`EmulatorGateway`**:
   - `create_payment`: when `ENABLE_DEV_PAYMENTS=true` returns `PENDING` with
     `confirmation_url=/api/v1/dev/orders/{order_public_id}/simulate-payment`;
     otherwise the previous `SUCCEEDED` / `confirmation_url=None` behavior.
   - `get_payment`: in dev mode returns `SUCCEEDED` for any id (amount/currency
     are taken from the cached creation result so verification passes).
   - Settings are read at call time, so toggling the flag does not require
     rebuilding the cached gateway.
8. **Tests (`backend/tests/test_webhook.py`, 11 tests)**:
   - successful webhook -> payment COMPLETED, order PAID, event `processed`;
   - duplicate event -> `duplicate`, one event row, state unchanged;
   - missing payment -> `payment_not_found`, event `received`;
   - amount mismatch and gateway-status mismatch -> `mismatch`, no state change;
   - already COMPLETED -> `already_completed`, event `skipped`;
   - endpoint returns 200 `{"status": "processed"}`;
   - YooKassa IP allowlist rejects an unknown IP (403) and accepts an allowed
     one (`payment_not_found`, 200);
   - dev simulator full path: create PENDING -> simulate-payment (303) ->
     COMPLETED/PAID;
   - simulator disabled -> 404.

## Changed files

New:
- `backend/app/services/webhook_service.py`
- `backend/app/api/v1/endpoints/webhooks.py`
- `backend/app/api/v1/endpoints/dev_payments.py`
- `backend/tests/test_webhook.py`
- `to_Mentor/step_06_PZ-1.5.md`

Modified:
- `backend/app/core/config.py`
- `backend/app/services/emulator_gateway.py`
- `backend/app/main.py`
- `.env.example`
- `docker-compose.yml`

## Tests

```
bash backend/clean_chain_test.sh
# PASSED: all required tables present, DB at head

cd backend && uv run pytest tests/ -q
# 661 passed, coverage 81.13% (fail_under=80)
# app/services/webhook_service.py: 58 stmts, 0 missed (100%)

cd frontend && npm run test && npm run build
# 533 passed (51 files); tsc -b + vite build ok

bash order_smoke.sh   -> PASSED (emulator, ENABLE_DEV_PAYMENTS=false)
bash refund_smoke.sh  -> PASSED
```

## Commit

Message: `feat(payments): add idempotent YooKassa webhook and dev simulator`
Hash: see `git log -1` / final message.

## Deviations from the mentor plan and rationale

1. **`NoDecode` for `YOOKASSA_WEBHOOK_IPS`**: pydantic-settings JSON-decodes
   complex env values before validators, so an empty placeholder or CSV string
   would fail at startup. `NoDecode` + a `mode="before"` validator keeps the
   required `list[str]` type while supporting both forms.
2. **Non-`payment.succeeded` events**: the subtask only defines the success
   transition, so any other event type is treated as `mismatch` and the event is
   marked `error` rather than silently ignored. This avoids applying an
   undefined transition.
3. **"Always 200"**: known outcomes return 200. Malformed JSON returns
   `{"status": "ignored"}` and unexpected processing errors return
   `{"status": "error"}`, both with 200, so YooKassa does not retry. Errors are
   logged. Note: per this requirement, internal transient errors do not trigger
   a YooKassa retry.
4. **`payment_event.payment_id`**: set as soon as the payment is found (audit
   link). The column already existed and is nullable; not required by the
   transition logic but useful for diagnostics.
5. **IP check uses only `request.client.host`**: `X-Forwarded-For` is
   deliberately not trusted. Behind a reverse proxy the deployment must map
   real client IPs (trusted-proxy configuration is out of scope for this
   subtask).
6. **Emulator settings read at call time**: `get_settings()` is resolved inside
   `create_payment`/`get_payment` so the dev flag can be toggled without
   recreating the lru-cached gateway; with the flag off, behavior is byte-for-
   byte the same as before.
7. **Extra tests** beyond the required list: gateway-status mismatch, allowed-IP
   acceptance and disabled-simulator 404, to cover the branch logic directly.

## Ready to push / blockers

- Ready to push: yes (push was not performed).
- Blockers: none.
