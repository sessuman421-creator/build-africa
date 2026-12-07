# Build Africa

Backend architecture and phased Django + PostgreSQL implementation for Bridge
Africa—a multi-country platform connecting African professionals, startups,
investors, organisations, opportunities, communities, and mentorship across
countries, currencies, and languages.

## Development setup

The recommended development environment is the provided VS Code dev container.
It starts Django's Python container and PostgreSQL 16; the database uses the
named Docker volume `bridge_africa_pgdata`, so its data survives container
recreation. Run `docker compose -f .devcontainer/docker-compose.yml up -d` to
start the services outside VS Code.

From the repository root, install the backend dependencies and run migrations
and tests:

```sh
python -m pip install -r backend/requirements.txt
python backend/manage.py migrate
python backend/manage.py test
```

PostgreSQL connection settings are read from `POSTGRES_DB`, `POSTGRES_USER`,
`POSTGRES_PASSWORD`, `POSTGRES_HOST`, and `POSTGRES_PORT`. The dev container
supplies local defaults and connects to the `db` service. When running Django
directly on the host, set `POSTGRES_HOST=localhost`. Use a local `.env` file
for overrides; `.env` files are ignored by Git.

`DJANGO_DEBUG` defaults to enabled for local development. Set
`DJANGO_SECRET_KEY` to a private, randomly generated value before deployment;
production settings refuse to start with debug disabled if that key is missing.

## Authentication

The API is rooted at `/api/v1/`. Password authentication issues short-lived
JWT access tokens and rotating refresh tokens:

- `POST /auth/register/` and `POST /auth/login/`
- `POST /auth/token/refresh/`
- `POST /auth/logout/` (authenticated; blacklists the submitted refresh token)
- `GET /auth/me/` (authenticated)

Send access tokens as `Authorization: Bearer <access-token>`. Social sign-in
and linking accept a provider-issued credential in a JSON `credential` field:

- `POST /auth/social/{google|apple|github|amazon|microsoft}/`
- `POST /auth/social/{google|apple|github|amazon|microsoft}/link/`

Sign-in creates an account only when the required country code is supplied for
a new account. Linking requires an existing authenticated session. Provider
client IDs and secrets are read from `GOOGLE_CLIENT_ID` /
`GOOGLE_CLIENT_SECRET`, `APPLE_CLIENT_ID` / `APPLE_CLIENT_SECRET`,
`GITHUB_CLIENT_ID` / `GITHUB_CLIENT_SECRET`, `AMAZON_CLIENT_ID` /
`AMAZON_CLIENT_SECRET`, and `MICROSOFT_CLIENT_ID` /
`MICROSOFT_CLIENT_SECRET`. Configure only the providers enabled for the
deployment; no provider credentials are stored in the database.

## Discovery, pagination, and API schema

Profile, organisation, opportunity, and community collections support
`search=<term>` plus structured filters for their relevant model fields. Array
filters accept comma-separated values, for example
`/api/v1/opportunities/?country_codes=NG,GH&opportunity_type=grant`. Filtering
is applied only after each endpoint's visibility and ownership scope.

Other collections use page-number pagination (`page` and optional
`page_size`, capped at 100). Opportunities, messages, community posts, and
notifications use signed keyset cursors ordered by `(created_at, id)`; follow
the returned `next` or `previous` URL rather than constructing cursor values.
Message history can be narrowed to one accessible conversation with its
`conversation` UUID query parameter.

The generated OpenAPI document is available at `/api/schema/`, with Swagger UI
at `/api/docs/` and ReDoc at `/api/redoc/`.
