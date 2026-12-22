# GrowthOS cloud setup

The application already supports PostgreSQL via DATABASE_URL. This package adds a cloud-mode check so a missing connection string cannot silently create a local database.

1. In Supabase, open your project and use Connect to obtain the PostgreSQL connection URI. Use the session pooler URI if your host cannot reach the direct connection. Keep the password private.
2. On your Python hosting service, set DATABASE_URL to that URI and GROWTHOS_CLOUD=1. Install requirements.txt. Set HOST=0.0.0.0 and use the host's PORT.
3. Start with python app.py for local testing only. The included HTTP server is not intended for public production deployment. Before exposing it publicly, use a production server and arrange a security review.
4. The app creates its tables on startup. This is not Supabase Auth; it uses the existing GrowthOS account system. A database connection alone does not host the application.
5. Register a test account, save a test record, sign out, sign in, and verify it remains. Restart the application and verify again.

No cloud credentials are included. No existing local database is migrated or deleted.
