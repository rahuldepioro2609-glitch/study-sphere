# StudySphere

StudySphere is a Flask study planner and student performance workspace with private per-user records, syllabus tracking, study scheduling, focus sessions, analytics, and PDF reports.

## Requirements

- Python 3.10 or later
- Windows 11 and VS Code (also works on macOS/Linux)

## Windows 11 + VS Code setup

1. Open the `studysphere` folder in VS Code.
2. In the integrated PowerShell terminal, create and activate a virtual environment:

   ```powershell
   py -3 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

3. Install dependencies:

   ```powershell
   python -m pip install -r requirements.txt
   ```

4. Configure a persistent secret key for deployments. In a development terminal you may set one for the session:

   ```powershell
   $env:STUDYSPHERE_SECRET_KEY = "replace-with-a-long-random-secret"
   ```

   For production, also configure `STUDYSPHERE_DATABASE_URI` and serve behind HTTPS. Set `STUDYSPHERE_SECURE_COOKIES=1` when deploying on HTTPS.

5. Initialize the SQLite database and run the app:

   ```powershell
   python -c "from app import app; print(app.config['SQLALCHEMY_DATABASE_URI'])"
   python app.py
   ```

   The database is created automatically at `instance/studysphere.db`. Open `http://127.0.0.1:5000`.

6. To load the sample B.Tech CS account and records, stop the server, run `python seed.py`, and start the app again. Demo login:

   - Email: `demo@studysphere.app`
   - Password: `StudySphere123!`

   The seed script is idempotent and does not overwrite an existing demo account. Change the demo password before using the demo account in a shared environment.

## Testing

Run the end-to-end route and CRUD smoke tests with:

```powershell
python -m unittest discover -s tests -v
```

The test suite uses an isolated in-memory SQLite database. It exercises signup/login, data ownership, CRUD flows for subjects, topics, marks, plans, notes, tasks, profile settings, focus sessions, analytics and each PDF report.

## Application structure

- `app.py`: application factory, CSRF enforcement, extensions and blueprint registration.
- `models.py`: SQLAlchemy models and relationships.
- `blueprints/`: auth, dashboard, marks, planner, syllabus, focus, notes, analytics and reports.
- `templates/`, `static/`: responsive UI, charts and focus timer.
- `seed.py`: realistic sample data for DBMS, OS, DSA, Computer Networks and Linear Algebra.

Every mutating form requires a session CSRF token. Object lookups are scoped to the logged-in user. Dashboard, analytics and planner guidance use Flask-Caching's in-memory `SimpleCache`; successful writes invalidate the affected user's cached aggregates.

## Deployment notes

Set a high-entropy `STUDYSPHERE_SECRET_KEY`, configure an appropriate persistent database URI, use HTTPS, set `STUDYSPHERE_SECURE_COOKIES=1`, and run behind a production WSGI server such as Waitress or Gunicorn. `SimpleCache` is per-process and suitable for a single-instance deployment; use a shared cache backend if running multiple workers.
