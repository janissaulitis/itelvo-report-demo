# Decision log

- 2026-12-07: Built the report as a Python script plus a Streamlit upload app, so the Google Sheet prototype can be rebuilt automatically from raw exports. Same rules as the sheet.
- 2026-12-07: Verified against the sheet: 3166 rows used / 13 held back, 2,456.28 h, week 16 Nov 668 closed, Dario 51.18 h, Kira 44.2 min, Mira low output in week 23 Nov.
- 2026-12-07: Timestamps without a time are held back, not guessed (caught an export bug this way).
- 2026-12-07: A failed self-check stops publishing; nothing half-built reaches managers.
- 2026-12-07: Private repo; all demo data invented. Windows launcher for offline use, Streamlit Community Cloud as online backup.
- 2026-12-07: Added a GitHub Action that opens the app every 6 hours so it does not fall asleep before a demo.
- 2026-12-07: App shows the raw exports as they arrive, and the held-back rows next to their original raw rows, so the cleaning can be checked by eye.
- 2026-12-07: Linked the Google Sheet prototype (view-only) from the app.
