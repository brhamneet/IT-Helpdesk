# IT Helpdesk Ticket Management System

A lightweight IT support ticket application built with **Flask** and **SQLite**. Employees can submit and track their own tickets. IT agents can view all tickets, update status and priority, assign or unassign agents, and communicate through comments.

## Features

- Employee registration and login; IT agent accounts created by an administrator.
- Password hashing using Werkzeug.
- Role-based access: employees see only their own tickets; agents can manage all tickets.
- Ticket categories, priorities, status workflow, comments, title search, and filters.
- Status counts and a responsive, accessible interface.
- CSRF token validation on all POST requests.
- Parameterized SQL queries, server-side validation, database constraints, and foreign-key enforcement.
- Secure session cookie defaults and protection against external `next` redirects.

## Requirements

- Python 3.10 or newer (recommended)
- pip

## Installation

### Windows (PowerShell)

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:SECRET_KEY = py -c "import secrets; print(secrets.token_hex(32))"
flask --app app init-db
flask --app app create-staff "IT Admin" admin@example.com
flask --app app run
```

### Linux / macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
flask --app app init-db
flask --app app create-staff "IT Admin" admin@example.com
flask --app app run
```

Open <http://127.0.0.1:5000>. Employees can register through the site. The `create-staff` command prompts for the agent password.

**Important:** Set a stable, random `SECRET_KEY` before running the app. If it is not set, a temporary key is generated and all sessions will be invalidated when the app restarts. Keep the key private and do not commit it to source control.

## Production deployment notes

The built-in Flask development server is for local development only. For production:

1. Set a strong, persistent `SECRET_KEY` through your hosting provider's environment configuration.
2. Run behind a production WSGI server (for example, Waitress on Windows or Gunicorn on Linux) and HTTPS.
3. Set `SESSION_COOKIE_SECURE=True` when HTTPS is enabled.
4. Restrict database-file and backup access to the application account.
5. Add login rate limiting and an account recovery process before exposing the app publicly.
6. Back up the SQLite database regularly. For multiple application instances or heavier concurrent use, consider PostgreSQL.

## Useful commands

```bash
flask --app app init-db
flask --app app create-staff "Agent Name" agent@example.com
flask --app app run
```

`init-db` creates missing tables and indexes. It does not migrate an existing database schema. Back up and migrate an existing database before replacing an older schema.

## Project structure

```text
helpdesk/
├── app.py
├── schema.sql
├── requirements.txt
├── README.md
├── static/
│   └── style.css
└── templates/
    ├── auth.html
    ├── base.html
    ├── index.html
    ├── new.html
    └── ticket.html
```
