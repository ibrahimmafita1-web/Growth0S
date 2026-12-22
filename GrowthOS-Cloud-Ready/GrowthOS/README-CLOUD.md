# GrowthOS Cloud & design update

Local mode remains the default: `python app.py` (SQLite in growthos.db).

## Cloud database
1. Create a Supabase project (or managed PostgreSQL database).
2. In your hosting provider's secret environment settings set DATABASE_URL to the PostgreSQL connection URI supplied by the provider (use TLS, e.g. sslmode=require). Do not commit or share the URI.
3. Install dependencies with `python -m pip install -r requirements.txt`.
4. Deploy this folder to a persistent Python web service with start command `python app.py`, HOST=0.0.0.0, and the platform-provided PORT. Set GROWTHOS_HTTPS=1 behind HTTPS. The app creates its tables on first start; use a dedicated database and restricted database role with schema creation privileges.
5. Use the HTTPS address supplied by your host. A database alone does not host the application.

This is a deployment starter, not a production security certification. The included Python HTTP server is intended for local use; before public deployment use a production server/reverse proxy and add rate limiting, CSRF protection, monitoring, tested backups and security review. No cloud project is automatically created or connected.

## Existing data
Cloud mode starts with an empty database. It does NOT automatically migrate your SQLite records or synchronize two databases. Back up growthos.db before any changes. Keep using local mode until a tested migration has been performed. Never upload the database publicly. Cloud database credentials must remain server-side.

## Design
New GrowthOS mark, responsive sign-in screen, navigation icons and refreshed teal visual system. Existing records and module workflows are retained.
