# PZ-1.2 - Real YooKassa payment gateway

## Status

DONE (waiting for "APRUV" before the next subtask). Push was not performed.

## Goal

Add `YooKassaGateway` behind the existing `PaymentGateway` interface:
create/get payments via YooKassa API v3 with Basic auth and an
`Idempotence-Key`. With empty keys the factory still returns
`EmulatorGateway`, so behavior without keys is unchanged.

## What was done

1. **New `backend/app/services/yookassa_gateway.py`**:
   - `YooKassaGateway(PaymentGateway)`, class attribute `provider = "yookassa"`.
   - Constructor `(shop_id, secret_key, return_url, api_url, timeout)` creates a
     reusable `httpx.AsyncClient` with Basic auth, `base_url` and
     `httpx.Timeout(timeout, connect=5.0)`.
   - `create_payment()`: POST `/payments` with amount, description,
     `confirmation.redirect.return_url`, `metadata.order_public_id` and the
     `Idempotence-Key` header; parses the response into `GatewayPayment`.
   - `get_payment()`: GET `/payments/{external_id}` with the same parsing.
   - `_request()` logs request failures without secrets (only method + URL + HTTP
     status) and re-raises `httpx.HTTPError`/`HTTPStatusError`; `process_payment`
     already turns that into `Payment(status=FAILED)`.
   - `map_yookassa_status()`:
     `pending`/`waiting_for_capture` -> PENDING, `succeeded` -> SUCCEEDED,
     `canceled` -> CANCELED, unknown -> warning + PENDING (safe default).
   - `aclose()` to close the underlying client.
2. **Factory `payment_factory.py`**: removed the `NotImplementedError`; with
   `PAYMENT_GATEWAY=yookassa` and non-empty `YOOKASSA_SHOP_ID` /
   `YOOKASSA_SECRET_KEY` it now returns `YooKassaGateway`. Missing keys still
   raise `RuntimeError` (fail-fast); empty/`emulator` still return
   `EmulatorGateway`.
3. **Tests `backend/tests/test_yookassa_gateway.py`** (15 tests):
   - request URL/method/headers/body for `create_payment`
     (including `Idempotence-Key` and redirect `return_url`);
   - response parsing (`external_id`, status, amount, currency, provider,
     `confirmation_url`, `paid_at`), missing confirmation -> `None`;
   - `get_payment` URL and parsing;
   - status mapping for all four known values + unknown -> PENDING + warning;
   - HTTP 401/500 raise `httpx.HTTPStatusError`;
   - factory: yookassa + keys -> `YooKassaGateway`, no keys -> `RuntimeError`,
     empty/`emulator` -> `EmulatorGateway`.
   - `httpx.MockTransport` is used; no new dependencies.
4. **`test_payment_gateway.py`**: factory test now expects `YooKassaGateway`
   instead of `NotImplementedError`; helper settings include the YooKassa
   return/API URL fields.
5. **`.env.example` / `docker-compose.yml`**: already contained
   `PAYMENT_GATEWAY`, `YOOKASSA_SHOP_ID`, `YOOKASSA_SECRET_KEY`,
   `YOOKASSA_RETURN_URL`, `YOOKASSA_API_URL`, `WEBHOOK_SECRET` with empty
   placeholders from PZ-1.1; no changes were required.

## Changed files

New:
- `backend/app/services/yookassa_gateway.py`
- `backend/tests/test_yookassa_gateway.py`
- `to_Mentor/step_04_PZ-1.2.md`

Modified:
- `backend/app/services/payment_factory.py`
- `backend/tests/test_payment_gateway.py`

## Tests

```
bash backend/clean_chain_test.sh
# PASSED: DB at head 9d4c1b7e2a55, 16 tables in the model smoke

cd backend && uv run pytest tests/ -q
# 648 passed, coverage 81.20% (fail_under=80)
# yookassa_gateway.py: 45 stmts, 3 missed (only the httpx.HTTPError log branch)

cd frontend && npm run test && npm run build
# 531 passed (51 files); tsc -b + vite build ok

bash order_smoke.sh   -> PASSED (emulator, keys empty)
bash refund_smoke.sh  -> PASSED (emulator, keys empty)
bash promo_smoke.sh   -> pre-existing script bug (see Deviations)
```

## Commit

Message: `feat(payments): implement YooKassa gateway`
Hash: see `git log -1` / final message.

## Deviations from the mentor plan and rationale

1. **`GatewayPayment.provider`**: the field already exists (added in PZ-1.3),
   so the interface was not changed for this subtask.
2. **`aclose()`**: not in the task list, but the gateway owns an
   `httpx.AsyncClient`; tests must close it to avoid unclosed-client warnings.
   The application (lru-cached gateway) does not yet close it on shutdown -
   a lifecycle hook is out of scope for PZ-1.2.
3. **`_parse_payment` as a staticmethod**: pure parsing, no instance state
   needed; keeps `create_payment`/`get_payment` small and identical.
4. **Tests mock the client via `httpx.MockTransport`** by replacing the private
   `_client` inside the fixture. The constructor does not accept a transport,
   and adding a test-only parameter to the public contract was not justified.
5. **Docker image rebuild**: `httpx` was moved to runtime dependencies in
   PZ-1.1, but the existing `shopflow-backend` image was built before that, and
   `docker compose up` reuses it. The backend failed to start with
   `ModuleNotFoundError: No module named 'httpx'`, so `docker compose build
   backend` was run before `clean_chain_test.sh`. This is an environment
   refresh, not a code change.
6. **`promo_smoke.sh`** still fails on the pre-existing line 292
   (`jq -r .detail.reason`, while `reason` is at the top level). The script is
   out of scope and must not be changed; it is unrelated to payments.

## Ready to push / blockers

- Ready to push: yes (push was not performed).
- Blockers: none. `promo_smoke.sh` is a known pre-existing script bug and does
  not block this subtask.
