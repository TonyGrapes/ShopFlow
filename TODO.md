# TODO / техдолг ShopFlow

> Актуально на **2026-11-29**. HEAD: `d406bc2`, рабочее дерево чистое (push не выполнялся — по договорённости его делает пользователь).

## Сводка

| Метрика | Результат | Статус |
|---|---|---|
| Frontend tests | **531 passed** (51 файл) | ✅ |
| Frontend line coverage | **99.82%** (branch 98.37%, funcs 97.59%) | ✅ |
| Frontend ratchet (`vitest.config.ts`) | **98%** (старт серии — 18%) | ✅ |
| Backend tests | **616 passed** | ✅ |
| Backend coverage | **80.31%** (`fail_under=80`) | ✅ |
| Backend lint (CI-scope) | `ruff check app/ tests/ alembic/` — ok | ✅ |
| Frontend lint/build | eslint + oxlint + `tsc -b` + vite build — ok | ✅ |
| `clean_chain_test.sh` | **PASSED**: 16 таблиц, alembic head `707b2e32f1a4`, smoke 15 таблиц, MinIO policy ok | ✅ |

---

## 1. Инфраструктура, CI, сборка

| Пункт | Что сделано | Что исправлено | Успешность | Причина |
|---|---|---|---|---|
| Backend healthcheck | `--start-period=60s` в `backend/Dockerfile` | Ложные падения `up --wait` на медленном runner'е | ✅ healthy за 41.7s (alembic 20–25s + lifespan ≤17s), запас 18s | Без запаса старт мог не уложиться в healthcheck |
| Backend coverage gate | `fail_under` 78 → 80 | Слишком низкий порог при фактических 80.31% | ✅ 80.31% ≥ 80 | Порог должен отражать реальное покрытие |
| `docker-compose.prod.yml` | Проверен | — | ✅ наследует `pgsty/minio` из базового compose, правок не требует | Убедиться, что prod не разъехался с dev |
| Пароль `db-test` | `docker-compose.yml`: `${POSTGRES_TEST_PASSWORD:-shopflow_password_2026}`; `tests/conftest.py` подставляет `POSTGRES_TEST_PASSWORD` в `POSTGRES_PASSWORD` | Жёсткая зависимость от одного `.env.test` | ✅ `clean_chain` и 616 backend-тестов проходят; CI может задать любой пароль без sed | Тесты должны работать и локально, и в CI с другим паролем |
| pg_hba-ловушка | Задокументирована в `backend/README.md` | Неверная диагностика кред через `psql -h 127.0.0.1` внутри контейнера (loopback = trust) | ✅ описано для `db` и `db-test` | Экономит время при отладке доступа |
| Дубликат/несовместимость Vite | Оставлены `vite ^7` + `@vitejs/plugin-react ^5.2` | `plugin-react@6` требовал `vite ^8`, а `vitest@3` — `vite ≤7`; убран `as any` в `vitest.config.ts` | ✅ один `vite` в дереве, build/vitest зелёные | Устранить конфликт зависимостей и грязный каст |
| actionlint | Отдельный job `raven-actions/actionlint@v2` в CI | Отсутствие проверки workflow | ✅ job добавлен, локально actionlint ok | Ловить ошибки YAML/выражений до merge |
| Лишние env в CI | Убран `env: POSTGRES_*` у шага `db-test` в `ci.yml` | Дублирование/расхождение с compose | ✅ `db-test` пересоздан с нуля, пароль `shopflow_password_2026`, smoke 7/7 | Единый источник истины — compose + conftest |
| Трекер задач | `TODO.md` переписан в Done/Open; коммит `01b51fe` | Устаревший/неструктурированный список | ✅ поддерживается по ходу H-серии | Нужна прозрачная история и остаток |

---

## 2. Исправленные баги и мёртвый код

| Пункт | Что сделано | Что исправлено | Успешность | Причина |
|---|---|---|---|---|
| `FilterSidebar` stale bounds (H.8b) | `interacted = useRef(false)`, guard в debounce-эффекте, флаг ставится в `onChange` слайдера | При загрузке `bounds` (0 → 100/2000) debounce применял `onPriceChange(null, 0)` → `max_cost=0` | ✅ регрессионный тест; слайдер больше не сбрасывает максимум; catalog-тесты стабильны | Реальный пользовательский баг: каталог показывал 0 товаров после загрузки диапазона |
| Флейк catalog-слайдера (H.10) | В тесте ждём `toHaveValue("100")`/`"2000"` перед `fireEvent.input` | Гонка: событие слайдера уходило до применения bounds | ✅ повторные полные прогоны стабильны | Тест был недетерминированным, а не продукт |
| Legacy `src/pages/CatalogPage.tsx` | Удалён вместе с тестом; роутер использует `features/catalog/CatalogPage.tsx` | Мёртвый дубликат страницы | ✅ build/tests зелёные; ratchet временно 36 → 34 (удалён непокрытый код) | 0 импортов, поддержка двух каталогов не нужна |
| `ProtectedRoute` (H.20) | Удалён | Мёртвый дубликат `RequireAuth` | ✅ 0 использований, app shell 100%, ratchet 88 → 91 | Дублирование логики доступа |
| `FilterBar` (H.23) | Удалён | Мёртвый legacy-дубликат `FilterSidebar` (82 непокрытые строки) | ✅ 0 импортов, coverage 95.79 → 99.15, ratchet 93 → 96 | Тесты на мёртвый код не дают ценности |
| `CheckIcon` (H.25) | Удалён из `features/catalog/components/icons.tsx` | Неиспользуемый экспорт | ✅ 0 использований, coverage 99.50 → 99.82, ratchet 97 → 98 | Мёртвый код в покрытии |

---

## 3. Покрытие frontend (H.5–H.25)

| Эпик | Что сделано | Результат | Коммит |
|---|---|---|---|
| H.5 | `CartProvider` + `FavoritesProvider` тесты | оба 100%, ratchet 18 → 25 | `9d8f481` |
| H.6 | Расширены Cart/Favorites/Login; `routeState` в `render.tsx` | ratchet 25 → 28 | `d13ef0d` |
| H.7 | Orders/Product + legacy CatalogPage тесты | ratchet 28 → 36 | `edbc84c` |
| cleanup | Удалён мёртвый legacy `CatalogPage` | ratchet 36 → 34 | `b8f411a` |
| H.8a | Catalog utils/hooks тесты | coverage 39.88%, ratchet 34 → 37 | `4e4dfdf` |
| H.8b | `features/catalog/CatalogPage` (15 тестов) + фикс `FilterSidebar` | coverage 54.86%, ratchet 37 → 52 | `72469fe` |
| H.9 | `CheckoutPage` (19) + `AddressForm` | Checkout 99.05% (недостижимые 154–156), AddressForm 100%, coverage 62.30%, ratchet 52 → 59 | `4689698` |
| H.10 | `OrderDetailPage` (13) + фикс флейка слайдера | страница 100%, coverage 65.99%, ratchet 59 → 63 | `049c0a1` |
| H.11 | `RegisterPage` (14) | 184/187 (недостижимая resend-ветка), coverage 69.10%, ratchet 63 → 66 | `855840c` |
| H.12 | `AdminProductsPage` (18) | 100%, coverage 73.82%, ratchet 66 → 71 | `8570f94` |
| H.13 | `AdminUsersPage` (15) | 100%, coverage 77.20%, ratchet 71 → 74 | `10f085e` |
| H.14 | `AdminOrdersPage` (9) + shared `Pagination` | 100%, coverage 79.50%, ratchet 74 → 77 | `74bc86b` |
| H.15 | `AdminCategoriesPage` (11) | 100%, coverage 81.43%, ratchet 77 → 79 | `bc23e8f` |
| H.16 | `AdminDashboardPage` (16) + `RevenueChart`/`AdminLayout`/`ToastContainer` (4) | все 100%, coverage 83.68%, ratchet 79 → 81 | `7220180` |
| H.17 | `ProfilePage` (15) | 100%, coverage 86.97%, ratchet 81 → 84 | `5822f36` |
| H.18 | `AddressesPage` (14) + `AddressForm` | 100%, coverage 89.51%, ratchet 84 → 86 | `5a7c97a` |
| H.19 | `VerifyEmailPage` (8) | 100%, coverage 91.01%, ratchet 86 → 88 | `51ae8da` |
| H.20 | router/guards/providers/RootProviders/StorefrontLayout/App (13); удалён `ProtectedRoute` | все 100%, coverage 94.33%, ratchet 88 → 91 | `3d89575` |
| H.21 | `Header` (9) | 100%, coverage 94.51%, ratchet 91 → 92 | `00b3356` |
| H.22 | FavoriteButton/AddToCartButton/legacy ProductCard/ProductGrid/StatusBadge (26) | все 100%, coverage 95.79%, ratchet 92 → 93 | `20ea2a6` |
| H.23 | QuickView (15) + catalog ProductCard (17); удалён `FilterBar` | оба 100%, coverage 99.15%, ratchet 93 → 96 | `7fb3832` |
| H.24 | catalog Pagination (8) + RecentlyViewedStrip (5) | оба 100%, coverage 99.50%, ratchet 96 → 97 | `9c0d770` |
| H.25 | client/labels/useToast/CartPage/CatalogPage тесты; удалён `CheckIcon` | coverage 99.82%, ratchet 97 → 98 | `d406bc2` |

**История ratchet:** 18 → 25 → 28 → 36 → 34 → 37 → 52 → 59 → 63 → 66 → 71 → 74 → 77 → 79 → 81 → 84 → 86 → 88 → 91 → 92 → 93 → 96 → 97 → **98**.

---

## 4. Что осталось и почему не доделано

| Пункт | Статус | Почему не доделано / условия |
|---|---|---|
| 10 недостижимых строк coverage | ⏸ отложено | Защитные проверки, недостижимые через UI; покрытие потребует рефакторинга или удаления defensive-кода — риск больше пользы. Список ниже. |
| `CartPage` 68–69 | ⏸ | Guard нижней/верхней границы количества и pending: кнопки `−/+` уже disabled на границах и во время pending. |
| `CheckoutPage` 154–156 | ⏸ | Guard `selectedAddressId === null`: кнопка «Оформить заказ» disabled через `canSubmit`. |
| `RegisterPage` 83–85 | ⏸ | Guard невалидного email в resend: экран «Проверьте email» достижим только после валидного email, поле там не редактируется. |
| `FavoritesProvider` 120 | ⏸ | Ветка дубликата при добавлении: `pendingIds` блокирует конкурентные вызовы, серверный dedupe не воспроизводится в тесте. |
| `useCatalogFilters` 139 | ⏸ | Закрывающая скобка exhaustive-switch без `default`; недостижима по типам. |
| 100% line coverage | ⏸ не цель | Упирается в пункты выше; текущий gate 98% даёт запас и не провоцирует «тесты ради тестов». |
| Отдельный `backend/.env.db-test` | ⏸ опционально | Текущая схема рабочая; отдельный файл лишь уменьшит шум `docker compose config` переменными `POSTGRES_*`. |
| Branch/function coverage gates | ⏸ отложено | v8 даёт странные числа для непокрытого кода (vitest-dev/vitest#2390). Сейчас gate только по `lines` (99.82%, порог 98). |
| `backend/scripts/upload_test.py` F541 (5 шт.) | ⏸ вне scope | Pre-existing; CI проверяет только `app/ tests/ alembic/`, файл не относится к приложению. Исправить отдельным chore-коммитом при желании. |
| Push в remote | ⏸ по договорённости | Коммиты локальные; push выполняет пользователь. |

---

## 5. Как проверялось (последний полный прогон)

```bash
# frontend
npm run lint:eslint && npm run lint && npm run build && npm run test:coverage
# → 531 passed, lines 99.82%, ratchet 98

# backend (CI-scope)
uv run ruff check app/ tests/ alembic/ && uv run pytest tests/ -q
# → 616 passed, coverage 80.31%

# инфраструктура (разрушает volumes)
bash backend/clean_chain_test.sh
# → PASSED: 16 таблиц, alembic head, smoke 15 таблиц, MinIO policy
```
