# Veristock One

Veristock One is a deterministic inventory verification, stocktaking and procurement platform. The target MVP includes a FastAPI backend and three browser workspaces: Veristock management, field operations and the client portal. The current React application provides initial management and client workspaces; the responsive browser field workspace remains planned, while a separate Flutter Android field app supports online stocktake capture.

**Architecture:** Modular monolith · FastAPI · Python · SQLAlchemy 2.x · Alembic · PostgreSQL · React + TypeScript

**Scope:** Deterministic inventory management, stocktaking, reconciliation, reporting and replenishment. No AI provider or AI dependency is included in this delivery.

## Current implementation status

The repository is a modular-monolith MVP foundation with a tenant-aware FastAPI backend, PostgreSQL persistence, a React PWA client portal and a Flutter Android field application.

Implemented capabilities:

- Self-service customer onboarding: open account registration, instant client-organization creation with the creator granted client-administrator access, and a default branch provisioned atomically. Platform-side enrollment remains available for managed onboarding but is not required for normal customers.
- Organization discovery and join requests, with tenant-admin approval/decline and constrained stock-taker/read-only role grants.
- Single-use, 72-hour organization invitations with shareable invite links, account creation at redemption, and existing-account acceptance.
- Tenant-scoped organizations, branches, contacts, memberships, roles and permission checks.
- Explicit branch staff assignments with tenant-scoped membership validation, duplicate protection, assignment provenance and client-administrator management APIs.
- JWT authentication, browser refresh-cookie flow, identity context and platform administration APIs.
- Tenant-scoped inventory catalogue creation, stock-on-hand reads and branch opening balances.
- Append-only stock movement records for opening balances, sales, batch receipts/issues, transfers, supplier returns, manual adjustments, reconciliations and controlled write-offs.
- Batch-aware FEFO issue, expiry/condition controls, quarantine/recalled states and immutable batch movement history.
- Supplier directory, purchase requisitions, value-based approval rules, purchase orders, partial goods receipts, supplier returns and delivery tracking APIs.
- FIFO cost layers, outbound cost allocations, transfer cost carry-forward, manual-adjustment cost restoration and immutable inventory valuation snapshots.
- Controlled stock write-offs with maker-checker approval, reason capture, atomic balance/ledger updates and idempotent posting.
- Reasoned manual stock adjustments through `POST /api/inventory/adjustments`, with actor provenance, idempotency, unit validation, non-negative balance enforcement and atomic ledger/projection updates.
- Branch-scoped stock movement history through `GET /api/inventory/movements`, including source, reason and actor metadata.
- Idempotent, atomic sales posting with unit validation and insufficient-stock protection.
- Physical stocktake creation with frozen branch/item expected quantities, blind count scope, immutable count observations, optional JPEG/PNG/WebP photo evidence, complete-round submission and recount rounds.
- React client workspace flows for item creation, opening balances, sales and stocktaking, including restoration of the latest open blind count and the current user's saved observations/evidence after a browser reload.
- Flutter Android field workflows for open stocktake retrieval, barcode matching, count capture, optional photo evidence upload and round submission. The field app restores the signed-in counter's own saved observations and attached-evidence metadata after reopening a stocktake; it does not expose other counters' in-progress blind counts.
- Installable PWA shell; service-worker caching is limited to static assets and does not cache authenticated API responses.
- Tenant-scoped deterministic inventory summary reporting, including branch totals and traceable source metrics.
- Tenant-scoped demand planning endpoint and client reporting table using posted sales velocity, current stock, days of cover, lead-time and safety-stock assumptions, and a configurable target coverage horizon. Branch/item replenishment policies are persisted through permission-protected APIs with actor provenance and applied automatically in branch-scoped forecasts; explicit request overrides take precedence. The client portal supports branch selection and inline policy management.
- CI coverage for Python 3.11–3.13, React production builds, Flutter analysis/tests and Android debug builds.

Important MVP boundaries still being completed:

- Branch assignments gate field stocktake scope, own-observation restoration, count creation/replay, round submission, evidence upload, inventory reads, sales posting/history, opening-balance replay, replenishment policies and reporting/forecast access. Full browser/Android role acceptance remains outstanding.
- Veristock staff cross-tenant stocktake assignment and evidence upload.
- Immutable stocktake reconciliation runs compare the frozen expected snapshot with submitted physical counts, classify shortages/surpluses/matches, enforce reviewer separation-of-duties and atomically post approved adjustments with stale-snapshot protection. A tenant-scoped supervisor review queue now lists submitted stocktakes with branch, latest-round and shortage/surplus totals; recount requests now require a standardized reason code and explanation, and recount, rejection and approval actions are exposed through an audited decision history; the client portal provides a permission-gated supervisor queue with variance summaries, approval, reason-coded rejection and decision-history review. Supervisor rejection requires a reason and reopens the stocktake in a new immutable count round. Financial variance, unmatched-item exceptions and controlled correction remain outstanding.
- Procurement management UI, invoice processing, external supplier/POS integrations, broader forecast evaluation and anomaly detection. Supplier, requisition, purchase-order, goods-receipt and supplier-return APIs are implemented; the management UI and portfolio-wide forecast accuracy/seasonality remain outstanding.
- Deterministic anomaly rules, financial variance reporting, broader forecast evaluation and seasonality remain outstanding. FIFO cost layers, outbound allocations and immutable valuation snapshots are implemented; the initial deterministic sales-velocity forecast, stockout-availability evidence and rolling-origin forecast evaluation are also implemented.
- Email delivery, password recovery, authentication rate limiting, owner-held Android release-key provisioning, production deployment approval, backup/restore verification and operational monitoring.
- Offline Android capture and conflict-safe synchronization are not enabled; current mobile count capture requires connectivity.

See [Product Architecture](docs/architecture/PRODUCT_ARCHITECTURE.md), [Domain Model](docs/architecture/DOMAIN_MODEL.md), and [MVP Acceptance Tracker](docs/MILESTONES.md).

## Quick start

Requirements: Python 3.11+, [uv](https://docs.astral.sh/uv/), and Docker if you use the container workflow.

```bash
uv sync --extra dev
cp .env.example .env
```

Set a unique high-entropy JWT_SECRET_KEY in .env before using login or authenticated identity endpoints. Public self-registration is disabled by default.

Run checks and start the API:

```bash
make check
make run
```

API documentation is available at http://127.0.0.1:8000/docs.


In a second terminal, run the browser application:

```bash
cd web
npm ci
npm run dev
```

Open http://localhost:5173. Vite proxies `/api` requests to `http://127.0.0.1:8000`; set `VERISTOCK_API_URL` in the web environment if the API runs elsewhere.

## Database and initial platform owner

SQLite is configured for local development using a separate Veristock database file. Configure DATABASE_URL in .env for PostgreSQL.

**Existing database warning:** if you previously ran the standalone inventory-core branch, do not point this product branch at its old backbone.db file. This branch has a different tenant-aware migration history. Keep the old file as a backup and use a fresh veristock.db or a separate PostgreSQL database for this branch.

Apply migrations:

```bash
make migrate-up
```

After migrations, bootstrap the first Veristock platform owner. Supply credentials through environment variables; do not place the password in shell history or source control.

```bash
export BOOTSTRAP_ADMIN_EMAIL="admin@example.com"
read -s BOOTSTRAP_ADMIN_PASSWORD
export BOOTSTRAP_ADMIN_PASSWORD
uv run python scripts/bootstrap_platform_admin.py
unset BOOTSTRAP_ADMIN_PASSWORD
```

The bootstrap command is idempotent for the same active account. It creates the initial platform organization, active membership and platform-owner role assignment. It does not create client organizations or invitations; those are subsequent product workflows.

## Security notes

- JWT issuer and access-token validator are composed from JWT_SECRET_KEY when configured.
- Protected identity routes require a valid bearer access token.
- Browser login/refresh/logout use HttpOnly refresh cookies and CSRF validation; browser responses do not expose refresh tokens.
- Select an organization with X-Organization-ID; the API verifies active membership before returning context.
- Role scope must match organization kind.
- Self-registration is disabled by default. Production onboarding will use controlled invitations.
- Invitation tokens are single-use, stored as SHA-256 digests and expire after 72 hours; delivery is not yet integrated with an email provider, so the token is returned once to the authorized inviter for secure delivery.
- Rate limiting and password-recovery flows remain implementation requirements before production release.

Review [SECURITY.md](SECURITY.md) before deployment.

## Deployment

The production container builds the React PWA and serves it from the FastAPI application on the same origin. This keeps browser refresh cookies, CSRF protection and `/api` calls on one HTTPS origin.

### Render

A Render Blueprint is provided in `render.yaml`. It provisions one Docker web service, a private PostgreSQL database and a persistent evidence volume. The API applies Alembic migrations with the pre-deploy command. The Blueprint generates a unique JWT signing secret and disables public self-registration.

Review the Blueprint plan and its resource costs before approving the first sync. The persistent evidence volume intentionally keeps the first deployment to one API instance; the current filesystem evidence adapter is not a shared object store and the service must not be horizontally scaled until that adapter is replaced. Configure backups and complete a restore drill before production data is entered.

After the first deployment, create the initial platform owner from the Render service shell using `scripts/bootstrap_platform_admin.py`. Supply `BOOTSTRAP_ADMIN_EMAIL` and `BOOTSTRAP_ADMIN_PASSWORD` as temporary environment values; never commit them or put a password in shell history. Client invitations currently return a one-time token for secure manual delivery; email delivery and password recovery are not yet implemented.

### Docker Compose

For a self-managed host, use `docker/compose.production.yml` with a separately managed PostgreSQL database, externally supplied `DATABASE_URL` and `JWT_SECRET_KEY`, TLS termination, persistent evidence storage, backups and monitoring. The production image listens on `PORT` (default 8000). See [Deployment Runbook](docs/DEPLOYMENT.md) for the full operator checklist.

## Frontend applications

### Web PWA

```bash
cd web
npm ci
npm run dev
```

The web application can be installed from supported browsers. Offline mode currently makes the static application shell available only; authenticated organization data is not cached and operational offline writes are not enabled.

### Flutter Android client

```bash
cd mobile
flutter pub get --enforce-lockfile
flutter analyze
flutter test
flutter run --dart-define=API_BASE_URL=http://10.0.2.2:8000/api
```

The default URL is for the Android emulator. Use the development machine's LAN IP for a physical device. The Android client provides authentication, secure session restoration, organization selection, open-stocktake retrieval, barcode-to-item matching, online count capture, optional photo evidence and count-round submission. Offline queueing and conflict-safe sync are not yet enabled. CI publishes a debug APK artifact for acceptance testing; a production APK/AAB requires the owner-held release keystore.

Client administrators can use the browser Team & access area to invite organization members, assign active members to branches and remove those assignments without deactivating their organization accounts. Invitations are single-use, expire after 72 hours and return a one-time token for secure manual delivery until an email provider is integrated. Field stocktaking endpoints enforce active branch assignments. Member invitation and assignment management remain permission-controlled.


Manual stock adjustments can be reversed through `POST /api/inventory/movements/{movement_id}/reversal`. The endpoint appends an exact compensating ledger event, requires a reason and `inventory.manage`, prevents duplicate reversals at the database level, and refuses a reversal that would make stock negative. Posted sale reversals remain a separate workflow.

## Self-service onboarding

Normal customer onboarding does not require a Veristock platform operator to approve an account or provision a tenant.

1. A user creates an account from the public sign-in screen. Production self-registration is enabled with `ALLOW_SELF_REGISTRATION=true`.
2. The user creates an organisation. The API atomically creates the client tenant, its first branch, a primary contact, an active membership and the `client_admin` role for the creator.
3. The administrator invites staff from **Team & access**. The platform issues a single-use invitation valid for 72 hours and returns a shareable link. With no outbound email provider configured, the administrator shares that link directly.
4. Invitees redeem the link in **Accept invite**. New users choose a password during redemption; existing users accept the invitation and sign in with their existing credentials.
5. Users who are not invited can search active organisations by business name and request stock-taker or read-only access. The tenant's administrator reviews requests in **Team & access** and approves or declines them.

### Self-service API

- `POST /api/auth/register` — create a user account.
- `POST /api/organizations/self-service` — create a tenant and grant the creator client-admin access.
- `GET /api/organizations/discover?q=...` — search active client organisations.
- `POST /api/organizations/{organization_id}/join-requests` — request membership.
- `GET /api/organizations/join-requests` — list requests for the selected tenant (requires `employee.invite`).
- `POST /api/organizations/join-requests/{request_id}/decision` — approve or reject a request.
- `POST /api/invitations` — create a 72-hour role-scoped invitation.
- `POST /api/invitations/accept` — redeem an invitation.

The membership-request table is introduced by Alembic revision `0040_org_join_requests`. A partial unique index prevents concurrent duplicate pending requests while allowing a user to reapply after a prior rejection.
