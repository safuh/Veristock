# Veristock One deployment runbook

## Deployment topology

The production image contains both the FastAPI service and the compiled React PWA. The browser application and `/api` routes share one HTTPS origin, preserving the browser refresh-cookie and CSRF model without cross-origin cookie configuration.

Render Blueprint resources:

- One Docker web service in Frankfurt, with a persistent evidence disk.
- One private PostgreSQL 17 database in the same region.
- An automatically generated `JWT_SECRET_KEY`.
- A pre-deploy Alembic migration command and database-backed readiness check.

The initial filesystem evidence adapter requires a persistent disk and one API instance. The container entrypoint creates and assigns the mounted evidence directory, then drops privileges to the unprivileged `app` account before starting the API. Do not increase the instance count or enable horizontal autoscaling while this adapter is in use. Multi-instance production requires a shared object-storage adapter, malware/content scanning, retention controls and end-to-end authorization tests.

## First deployment

1. Review `render.yaml`, the Render Blueprint resource plan and all recurring resource charges.
2. Approve the first Blueprint sync only after reviewing the proposed service, database, region, disk and plan.
3. Wait for the image build, pre-deploy migrations and `/api/health/ready` check to succeed.
4. Verify `/`, `/docs`, `/api/health/live` and `/api/health/ready` over HTTPS.
5. Create the initial platform owner by temporarily setting `BOOTSTRAP_ADMIN_EMAIL` and `BOOTSTRAP_ADMIN_PASSWORD` in the Render web service environment. The container entrypoint consumes both values once, runs `scripts/bootstrap_platform_admin.py` as the unprivileged application user, and removes them from the API process environment before startup. Confirm the bootstrap success log, then clear both values from Render's Environment page. Do not store credentials in Git or command history.
6. Sign in and verify platform organization context, client enrollment, tenant provisioning, role assignment and invitation creation.
7. Create a test client organization and branch. Exercise item creation, opening balances, batch receipts, sales, transfers, physical stocktaking, supervisor approval, reconciliation, supplier returns, stock write-offs and deterministic reporting.
8. Verify uploaded evidence can be retrieved by an authorized user and denied to another tenant.
9. Configure database backups and complete a restore drill before accepting operational data.

## Required production settings

The Render Blueprint supplies the database URL, generated JWT secret, production profile, disabled self-registration, JSON logging and persistent evidence directory. Keep the following operational constraints:

- TLS is mandatory; never expose the API over plain HTTP to real users.
- Keep `JWT_SECRET_KEY` private and rotate it only with a planned session invalidation procedure.
- Keep PostgreSQL private to the Render network and restrict database access.
- Keep evidence under the mounted persistent disk path.
- Keep `CORS_ORIGINS` empty for the same-origin PWA deployment unless a separately reviewed origin is introduced.
- Keep `CORS_ALLOW_CREDENTIALS=false` for the same-origin deployment.
- Configure alerting for failed deploys, readiness failures, database capacity and disk capacity.
- Back up the database and evidence volume; test restoration, not just backup creation.

## Mobile release

Build the Android APK against the deployed HTTPS API:

```bash
cd mobile
flutter pub get
flutter analyze
flutter test
flutter build apk --release --dart-define=API_BASE_URL=https://YOUR-VERISTOCK-HOST.onrender.com/api
```

A production release must be signed with a dedicated Android upload/release key. Keep the keystore and `key.properties` outside source control and back them up securely. The CI debug APK is for testing only. The current Android client requires connectivity for stocktake capture; offline capture and conflict-safe synchronization are not release claims.

## Release gates still requiring owner acceptance

- Full tenant/branch authorization and workflow tests on the production candidate.
- PostgreSQL upgrade and rollback rehearsal against a disposable database.
- Evidence authorization, size/type validation and retention review.
- Backup and restore drill.
- Monitoring, alerting, incident response and support ownership.
- Android physical-device acceptance and signed release-key custody.
- Operational acceptance of manual invitation delivery until email delivery and password recovery are implemented.
