# UniSupport

UniSupport is a coursework prototype for COM7033 at Leeds Trinity University. It replaces an email-and-spreadsheet student support process with a small Flask application in which students submit requests, assigned support officers manage those requests, and administrators oversee users, assignment, and the audit log.

The application code is at Git revision `f8ec21e`. Documentation in the working tree may be ahead of that commit until the report and diagrams are committed. This repository is a local prototype. It is not a production service, it is not UK GDPR compliant, and it is not a claim of security certification.

## Features

### Student

- Register and sign in. Public registration creates a student account only.
- Submit a support request in one of six categories: Academic, Financial, Wellbeing, Disability, Accommodation, or Other.
- See only their own requests, including status, description, and a public 16-character reference.
- Upload up to five PDF, JPEG, or PNG files with a new request, add one further file later, and download their own evidence.
- Exchange messages with the assigned officer after a case has been assigned. A closed case does not accept a new message.

### Support officer

- See only cases assigned to that officer.
- Change status among New, In Progress, Awaiting Student, and Closed.
- Add internal notes. Notes are encrypted and are not shown on the student page.
- Download evidence for an assigned case and exchange messages with the student.

### Administrator

The scenario asks for oversight of records and users. The exact screens below are design choices for that oversight:

- See counts and case metadata, without case descriptions, note text, or message text.
- Create an officer account and activate or deactivate officer accounts. Students and administrators are not deactivated here.
- Assign or reassign a case to an active officer. A stale form does not replace a newer assignment.
- Read the audit log. The log cannot be edited or deleted in the application, and IP addresses are not shown.

Closing a case sets its status to Closed. The application does not have a separate archive or retention function.

## Technology

The pinned dependencies in `requirements.txt` are:

- Flask 3.1.2, Flask-Login 0.6.3, Flask-SQLAlchemy 3.1.1, Flask-WTF 1.2.2, and WTForms 3.2.1
- email-validator 2.3.0
- cryptography 46.0.3, used for Fernet
- Flask-Limiter 3.12
- python-dotenv 1.1.1
- pytest 8.4.2
- bandit 1.8.6 and PyYAML 6.0.3

The installed Bandit release does not complete a scan on the Python 3.15 environment used for this project. That limitation is recorded in `docs/DEVELOPMENT_LOG.md`. This README does not treat Bandit as a completed or passed scan.

MongoDB is allowed by the coursework choice of store and is not used. The application uses SQLite through SQLAlchemy.

## Architecture

The browser talks only to the Flask application. `create_app` in `app/__init__.py` loads configuration, attaches the database, login, CSRF, and rate limiter, and registers the route blueprints. Pages are server-rendered Jinja templates. Small local scripts under `app/static/` improve navigation, the new-request file list, and success messages. They are same-origin files. There is no inline script and no remote font or script. SQLite stores accounts, cases, notes, messages, evidence metadata, and audit rows. Evidence bytes are stored as files under the upload directory, outside `app/static`. `SECRET_KEY` and the two Fernet keys come from the environment and are not stored in Git.

The architecture and trust-boundary diagrams are `docs/diagrams/system_architecture.mmd`, `docs/diagrams/database_erd.mmd`, and `docs/diagrams/data_flow_trust_boundaries.mmd`. They are explained in `docs/ASSESSMENT_REPORT.md`.

## Security controls

- Passwords are hashed. The policy requires 12 characters, with an uppercase letter, a lowercase letter, a digit, and a symbol. Web forms also limit the password to 128 characters.
- Sessions last 30 minutes, are refreshed on use, and do not use a remember-me cookie. The session cookie is HttpOnly and SameSite=Lax.
- Login uses one error message for an unknown email, a wrong password, and an inactive account. Login attempts are limited to 5 per minute per address, in process memory.
- State-changing forms use CSRF protection. Roles are checked on the server. Students see their own cases. Officers see assigned cases.
- Uploads are limited to PDF, JPEG, and PNG, checked by extension and file signature, stored under a random name, and downloaded as attachments.
- Staff notes use `NOTES_FERNET_KEY`. Messages use a different `MESSAGES_FERNET_KEY`. Case descriptions and evidence bytes are not encrypted.
- Case creation, uploads, status changes, notes, messages, and assignment are audited with the change. Creating, activating, or deactivating an officer in the browser is audited. The local `create-officer` and `create-admin` commands do not write those audit events. The audit viewer is read-only.
- Responses set `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and a Content-Security-Policy that allows only this origin and forbids framing. The policy does not use `unsafe-inline` or `unsafe-eval`.

## Local setup (Windows PowerShell)

From the project directory:

```powershell
py -m venv venv
.\venv\Scripts\Activate.ps1
.\venv\Scripts\python.exe -m pip install -r requirements.txt
```

If `venv` already exists, use the existing interpreter instead of creating another one.

Copy the example environment file and replace the placeholders locally. Do not commit `.env`.

```powershell
Copy-Item .env.example .env
```

`SECRET_KEY` must be set to a long random string. The application refuses to start without it. Generate two different Fernet keys and put each only in `.env`:

```powershell
.\venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Run that command twice. Put one result in `NOTES_FERNET_KEY` and the other in `MESSAGES_FERNET_KEY`. Do not reuse one key for both, and do not commit either value. The application starts without the keys, but saving a note or a message then fails closed and stores nothing. Changing or losing a key makes the matching stored text unreadable. The application does not create a replacement key.

`DATABASE_URL` and `UPLOAD_FOLDER` can stay at the example values. Do not set `MAX_CONTENT_LENGTH` in `.env`. Leave `SESSION_COOKIE_SECURE` unset for this local HTTP prototype. Set `SESSION_COOKIE_SECURE=1` only when the application is served over HTTPS.

Create the tables. After the virtual environment is activated, `python.exe` in `venv\Scripts` is the Python interpreter. `flask` is the command-line program installed in that environment:

```powershell
flask --app run init-db
```

Students register in the browser. Create an officer locally. The password is prompted twice and is not a command argument:

```powershell
flask --app run create-officer "Ada Officer" ada.officer@university.example
```

Create the first administrator the same way:

```powershell
flask --app run create-admin "Ada Admin" ada.admin@university.example
```

Assign an unassigned case to an active officer. The reference is the 16-character public id, not the numeric database id:

```powershell
flask --app run assign-case REFERENCE ada.officer@university.example
```

`assign-case` updates a case only when it is still unassigned. The web administrator screen can reassign a case. Neither command is a web route.

Start the application:

```powershell
.\venv\Scripts\python.exe run.py
```

It listens on `127.0.0.1:5000` with the debugger off. Open `http://127.0.0.1:5000`.

Run the full test suite:

```powershell
.\venv\Scripts\python.exe -m pytest -q
```

The current full-suite result, verified on 6 November 2026, is `167 passed in 74.71s`. The Stage 9 historical result remains `152 passed in 61.16s` and is not the result for the finished application. The tests use temporary SQLite files and temporary upload directories. They do not use `instance/sscms.db` or the project `uploads` directory.

Check installed dependencies against `requirements.txt`:

```powershell
.\venv\Scripts\python.exe -m pip check
```

The recorded result is `No broken requirements found.`

## Development and production

This prototype is for local HTTP. It does not send HSTS, and the session cookie is not marked Secure unless `SESSION_COOKIE_SECURE=1` is set behind HTTPS. A deployed copy would also need a durable rate-limit store, managed encryption keys, backups that preserve those keys, retention and deletion procedures, and a host that is not a single development process. Passing the automated tests does not show that the application is free of vulnerabilities or ready to hold real student records.

## Known limitations

- Case descriptions and evidence bytes are stored in plaintext.
- Uploaded files are not scanned for malware.
- Losing either Fernet key makes the matching notes or messages unreadable.
- Two overlapping uploads can both pass the five-file check.
- Login throttling is stored in process memory and covers login only.
- Login, logout, and evidence downloads are not audited. Audit rows, including IP addresses, are kept with no retention limit.
- An officer deactivated after a successful assignment can remain the assignee until an administrator reassigns the case.
- Registration tells an administrator or visitor when an email is already in use. Login does not.
- `create-officer` enforces the password composition rules but not the 128-character web limit. `create-admin` and the web forms enforce that limit.
- A student can open their own case with its numeric id as well as its public reference. Another student's id returns the same not-found page.
- There is no separate archive, export, or erasure function. Closed is a status.
- Bandit 1.8.6 does not complete a scan on this Python version because it still references `ast.Num`.

## Project layout

- `app/` application factory, models, routes, templates, and static files
- `tests/` automated tests
- `docs/ASSESSMENT_REPORT.md` coursework analysis
- `docs/DEVELOPMENT_LOG.md` stage record and command results
- `docs/EVIDENCE_REGISTER.md` planned screenshots, all still uncaptured
- `docs/diagrams/` architecture, data-model, and trust-boundary diagrams
- `instance/` local SQLite database, ignored by Git
- `uploads/` local evidence files, ignored by Git
- `.env.example` placeholder configuration
- `requirements.txt` pinned dependencies
- `run.py` local startup

## Documentation

- [Assessment report](docs/ASSESSMENT_REPORT.md)
- [Development log](docs/DEVELOPMENT_LOG.md)
- [Evidence register](docs/EVIDENCE_REGISTER.md)
- [Environment example](.env.example)
