# GrowthOS updated local build

Run `python app.py` inside this folder and open http://localhost:8000.
Stop the old server with Ctrl+C before starting. Back up growthos.db and copy it into this folder before starting if migrating existing data. Do not overwrite a newer database.

Dashboard: six-month income/expense and savings charts, expense categories and habit check-ins use stored data. Finance > Reconcile accounts compares linked transactions with an actual balance and records a separate adjustment. Opening account balances must be entered before tracking movements; unassigned transactions are not included in individual account balances. Existing investment opening holdings are not automatically deducted from accounts: enter opening balances after those purchases or record trades, not both. Review all account links before reconciling. This is a local balance reconciliation tool, not bank-feed reconciliation.

Settings > Account recovery generates a one-time recovery code. Store it securely; use Forgot password on the sign-in page to reset. Existing users must generate a code while signed in. There is no email recovery.

Reminders appear in-app while the app is open; background delivery and recurring schedules are not implemented. The app is local, not a hardened public internet deployment. Charts are basic SVG charts, not a complete advanced analytics suite.
