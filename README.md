# Waha Residences ERP

A functional property-management ERP prototype for Waha Residences. It combines building and room inventory, manager-scoped tenant operations, rental lifecycle workflows, monthly rent accounting, expenses, maintenance and owner reporting in one responsive application.

The implementation targets the recruitment assessment's 8-12 hour prototype scope. It emphasizes complete business workflows and database integrity rather than production-scale feature breadth.

## Demo

After setup, open [http://127.0.0.1:8080](http://127.0.0.1:8080).

Demo usernames:

| Role | Name | Username |
|---|---|---|
| Owner | Omar Al Waha | `owner@waha.demo` |
| Manager A | Aisha Rahman | `aisha@waha.demo` |
| Manager B | Bilal Khan | `bilal@waha.demo` |
| Manager C | Celine Joseph | `celine@waha.demo` |

Passwords are read from `DEMO_OWNER_PASSWORD` and `DEMO_MANAGER_PASSWORD` in the local `.env`. They are intentionally not stored in the repository.

## Technology

- React 19, TypeScript, Vite, React Router and TanStack Query
- Django 5.2 and Django REST Framework
- PostgreSQL through Psycopg 3
- Gunicorn and Nginx
- Docker Compose

## Quick Start

Prerequisites:

- Docker Engine with Docker Compose
- A reachable PostgreSQL database

1. Copy `.env.example` to `.env`.
2. Replace every placeholder, including database, Django and demo password values.
3. Create the shared web-proxy network if it does not already exist:

```bash
docker network inspect waha-erp-web >/dev/null 2>&1 || docker network create waha-erp-web
```

4. Build and start the application:

```bash
docker compose up -d --build
```

5. Populate the repeatable demonstration dataset:

```bash
docker compose run --rm --no-deps api python manage.py seed_demo --confirm
```

6. Open `http://127.0.0.1:8080` and sign in with a demo username.

The API container automatically runs `python manage.py migrate --noinput` before Gunicorn starts. The web container waits for the API and database health check.

## Environment

| Variable | Purpose |
|---|---|
| `POSTGRES_DB` | PostgreSQL database name |
| `POSTGRES_USER` | PostgreSQL user |
| `POSTGRES_PASSWORD` | PostgreSQL password |
| `POSTGRES_HOST` | Hosted PostgreSQL hostname |
| `POSTGRES_PORT` | PostgreSQL port, normally `5432` |
| `POSTGRES_APPLICATION_NAME` | Connection identifier visible in PostgreSQL activity |
| `DJANGO_SECRET_KEY` | Long random Django signing secret |
| `APP_ENV` | `production` by default; accepts `production` or `development` |
| `DJANGO_DEBUG` | Required as `true` or `false` only in development; ignored in production |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated request hostnames |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | Comma-separated HTTPS origins for deployment |
| `DJANGO_SECURE_COOKIES` | Set `true` when the public endpoint uses HTTPS |
| `DEMO_OWNER_PASSWORD` | Demo owner password, minimum 12 characters |
| `DEMO_MANAGER_PASSWORD` | Shared demo manager password, minimum 12 characters |

The two demo passwords must be different.

## Local Development

Backend setup uses the repository-local virtual environment requested for this project:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

Run Django commands from `backend` with the database and Django environment variables loaded:

```powershell
..\.venv\Scripts\python.exe manage.py check
..\.venv\Scripts\python.exe manage.py test
```

Frontend setup:

```bash
cd frontend
npm install
npm run dev
```

The Vite development server proxies `/api` to `http://localhost:8000`.

## Architecture

```text
Browser
  -> Nginx :8080
     -> static React application
     -> /api/* proxy
        -> Gunicorn / Django REST Framework
           -> hosted PostgreSQL
```

The project is organized by business domain:

- `accounts`: custom users, roles, sessions and append-only audit events
- `properties`: buildings, manager ownership and rooms
- `rentals`: tenants, building-movement history and agreement lifecycle
- `finance`: rent charges, payments, deposits, expenses and categories
- `maintenance`: repair lifecycle and room-blocking rules
- `reporting`: independently aggregated dashboards and alerts
- `frontend`: authenticated responsive ERP interface

Services contain transactional business operations. Views scope querysets by the current database assignment. Models and PostgreSQL constraints provide the final integrity boundary.

## Roles And Security

Owner:

- Reads the complete portfolio.
- Compares buildings and managers.
- Reassigns building ownership.
- Cannot perform manager operating transactions.

Manager:

- Sees only currently assigned buildings and their dependent records.
- Registers and assigns tenants.
- Manages reservations, check-in, renewal and checkout.
- Records payments, deposits, expenses and maintenance.

Security controls:

- Server-side Django sessions with HttpOnly cookies
- CSRF protection for login and every mutation
- Password hashing through Django authentication
- Database-scoped authorization checked on every request
- Out-of-scope object access returns `404`
- Row locks around assignment, rental, payment and maintenance transitions
- Nginx security headers and same-origin API proxying
- Secrets supplied only through environment variables

For a public server, terminate TLS in front of Nginx, set `DJANGO_SECURE_COOKIES=true`, provide the HTTPS origin in `DJANGO_CSRF_TRUSTED_ORIGINS`, and restrict database network access to the application host.

## Core Business Rules

### Property Access

- A building has one current active manager.
- Manager reassignment is owner-only and audited.
- Existing manager sessions reflect reassignment immediately.
- Building shutdown retains history but rejects new operations.

### Rooms

Room status is derived instead of stored:

```text
under maintenance -> open blocking maintenance request
occupied          -> active agreement
reserved          -> reserved agreement
available         -> otherwise
```

Database constraints allow only one live agreement and one open blocking request per room.

### Rentals

- Tenants are global people, separate from dated building-assignment history.
- Assignment history preserves the assigning and exiting managers.
- Reservations hold rooms without creating rent charges.
- Check-in creates monthly charges.
- Renewal retains the original monthly rent and appends charge periods.
- Checkout releases the room but never erases existing debt.
- A started rental month is billed in full; there is no proration.

### Finance

- Due dates retain the original check-in day and clamp at month end without drifting.
- Payments support partial and post-checkout collection.
- Request UUIDs make payment and deposit retries idempotent.
- Payment cannot exceed the locked charge balance.
- Deposits are separate from rent income and operating profit.
- Financial records are immutable through the application API.

Monthly reporting uses Dubai calendar dates:

```text
expected rent = active, non-cancelled charges due in selected month
collections   = rent payments received in selected month
expenses      = expenses dated in selected month
cash profit   = collections - expenses
```

### Maintenance

- Ordinary repairs do not alter occupancy.
- Blocking work requires reservation cancellation or tenant checkout first.
- Blocking work prevents reservation and check-in.
- Positive completion cost creates exactly one linked expense.
- Zero-cost completion creates no expense.

## Data Integrity

All Waha business tables include:

- `created_at`, `created_by`
- `updated_at`, `updated_by`
- `deleted_at`, `deleted_by`
- soft-delete-aware default managers

Additional safeguards include protected historical foreign keys, database check constraints, conditional unique constraints, globally stable references, idempotency UUIDs and an append-only audit log with before/after JSON snapshots.

Django framework tables are intentionally left under Django's native schema management.

## Demo Walkthrough

1. Sign in as Omar to review portfolio totals, building comparison, overdue balances, major expenses and repair alerts.
2. Reassign a building and verify that manager access changes immediately.
3. Sign in as Aisha to view only Oasis Court.
4. Register a tenant, assign the tenant to Oasis Court and reserve an available room.
5. Check in the reservation and verify that monthly charges appear.
6. Record a partial rent payment and review the remaining balance.
7. Create ordinary maintenance for an occupied room.
8. Check out a tenant, open blocking maintenance and complete it with an actual cost.
9. Confirm that the room becomes available and one linked maintenance expense exists.
10. Return to the owner dashboard and review the updated portfolio metrics.

Seeded scenarios also include an expiring agreement, checked-out debt, a future reservation, an urgent room block, a major expense and a renewed agreement.

## Testing

Run the complete backend suite against an isolated PostgreSQL test database:

```bash
docker compose run --rm --no-deps api python manage.py test accounts properties rentals finance maintenance reporting health
```

Run frontend validation:

```bash
cd frontend
npm run typecheck
npm run build
npm audit --audit-level=low
```

The suite covers authentication and CSRF, role scoping, stale-session reassignment, rental conflicts, month-end billing, partial and idempotent payments, checkout debt, deposits, expenses, maintenance blocking, reporting reconciliation and repeatable demo seeding.

## Operations

Useful commands:

```bash
docker compose ps
docker compose logs api
docker compose run --rm --no-deps api python manage.py showmigrations
docker compose run --rm --no-deps api python manage.py seed_demo --confirm
```

Before deployment:

- Back up PostgreSQL and test restoration.
- Use a dedicated least-privilege database user.
- Put TLS and request-rate limiting at the public reverse proxy.
- Store `.env` outside source control with restricted permissions.
- Change demo passwords or remove demo accounts.
- Run migrations once as a deployment job before horizontally scaling the API.

### Nginx Proxy Manager Deployment

For `erp.greedandfear.in`, first point the domain's DNS `A` record to the server's public IP. Keep ports `80` and `443` open for Nginx Proxy Manager.

Find the Docker network used by the Nginx Proxy Manager container:

```bash
docker inspect <npm-container-name> --format '{{range $name, $_ := .NetworkSettings.Networks}}{{$name}}{{"\n"}}{{end}}'
```

Set the returned network name and production Django values in `.env`:

```env
NPM_NETWORK=waha-erp-web
APP_ENV=production
DJANGO_ALLOWED_HOSTS=erp.greedandfear.in,localhost,127.0.0.1,api
DJANGO_CSRF_TRUSTED_ORIGINS=https://erp.greedandfear.in
DJANGO_SECURE_COOKIES=true
DJANGO_DEBUG=false
```

Production always forces Django debug off, even if `DJANGO_DEBUG=true` is accidentally present. For local development, use `APP_ENV=development` and explicitly set `DJANGO_DEBUG=true` or `false`.

Create the shared network once and attach the Nginx Proxy Manager container before starting the application:

```bash
docker network create waha-erp-web
docker network connect waha-erp-web <npm-container-name>
```

If either command reports that the network or connection already exists, no change is needed. Set `NPM_NETWORK=waha-erp-web` in `.env`.

Build and start the application:

```bash
docker compose up -d --build
```

Create a Proxy Host in Nginx Proxy Manager:

| Setting | Value |
|---|---|
| Domain Names | `erp.greedandfear.in` |
| Scheme | `http` |
| Forward Hostname / IP | `waha-erp-web` |
| Forward Port | `80` |
| Block Common Exploits | Enabled |
| Websockets Support | Optional; not required |

On the SSL tab, request a new Let's Encrypt certificate, enable Force SSL and HTTP/2, and accept the Let's Encrypt terms. HSTS can be enabled after confirming HTTPS works.

## Prototype Scope

Intentional constraints:

- Monthly billing only, as selected for the assessment.
- AED is the only currency.
- Dubai is the business timezone.
- No document uploads, email/SMS delivery or external payment gateway.
- No configurable custom roles beyond owner and manager.
- No payment reversal workflow; corrections require an explicit future design.
- No background job queue; charge generation occurs transactionally during check-in and renewal.

These choices keep the implementation understandable and demonstrable while preserving the data model needed for later expansion.
