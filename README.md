# Student Support Case Management System

Secure web application for COM7033 (Secure Software Development). A university Student Support Service currently handles wellbeing, academic, financial, disability, and accommodation requests by email and spreadsheets. This project will replace that process with a role-based web application that records cases, limits who can see sensitive data, and leaves an audit trail.

No application code exists yet. Nothing in this repository has been run or tested.

## Technology stack

The assessment requires Python and Flask, with data stored in SQLite or MongoDB. This project uses:

- Python
- Flask
- SQLite

Supporting libraries, exact versions, and install commands will be added when the application is introduced in later stages. MongoDB is allowed by the brief and is not the chosen store.

## User roles

| Role | Responsibility |
| --- | --- |
| Student | Submit support requests, view their own cases, upload supporting evidence, and view case status. |
| Support Officer | View assigned cases, update case status, add staff notes, and contact students. |
| Administrator | System oversight. The Moodle list of administrator tasks was cut off, so administrator screens are inferred until that list is confirmed. See below. |

## Project objectives

- Analyse the scenario and separate mandatory behaviour from inferred behaviour.
- Identify functional requirements and security requirements before implementation.
- Build the application in small stages, with Git history as evidence of the Secure Software Development Lifecycle.
- Justify each security control against the business context and a STRIDE threat model.
- Record testing evidence only from commands that were actually run.

## Installation

Installation steps will be completed as development progresses. There is no application to install or run at this stage.

Planned later steps, not yet verified:

1. Create a virtual environment (`venv`).
2. Install dependencies from `requirements.txt` once that file exists.
3. Copy `.env.example` to `.env` and replace the placeholders locally. Do not commit `.env`.
4. Initialise the SQLite database with the application’s own setup command once it exists.
5. Start the Flask development server.

`.gitignore` already excludes `venv/`, `.env`, database files, and `uploads/`.

## Mandatory vs inferred functionality

### Mandatory

From the Moodle brief:

- Design, develop, test, and evaluate a secure Flask web application.
- Analyse the scenario, identify functional and security requirements, conduct threat analysis, and justify implemented controls.
- Use Python and Flask. Store data in SQLite (chosen) or MongoDB (allowed, not chosen).
- Show SSDLC practice, testing evidence, and GitHub version-control history.
- Student: submit support requests, view their own cases, upload supporting evidence, view case status.
- Support Officer: view assigned cases, update case status, add notes, contact students.

From the scenario document:

- Support categories: Academic, Financial, Wellbeing, Disability, Accommodation, Other.
- Case statuses: New, In Progress, Awaiting Student, Closed.
- Case attributes used to judge sensitivity and access: student identifier, student name, course, support request identifier, description, submission date, case status, internal staff notes, last updated date, assigned support staff.
- Written analysis of business requirements, data sensitivity, STRIDE, ethics and data protection, and residual risk.

Security behaviour required so those rules can be enforced (not extra product features):

- Authentication and sessions, so roles exist.
- Authorisation checks, so a student sees only their own cases and an officer sees assigned cases.
- Validation, CSRF protection, safe templates, and parameterised database access.
- Audit logging, because the current email-and-spreadsheet process has poor auditing.
- Safe storage of uploaded evidence.
- Password hashing, and secrets kept out of Git.

### Inferred

Not stated in the visible Moodle bullets. These stay labelled as inferred in code and documentation:

- Administrator screens: manage users and roles, view all cases, assign officers, and view the audit log. The scenario asks for oversight of records and users, but the Moodle administrator list was truncated.
- Public self-registration. Login is required; open registration is not.
- Encrypting staff notes at rest. This is a planned control, not a verified one.
- Login rate limiting and extra security headers.

In-app messages are the planned way to meet the mandatory “contact students” requirement. Real email is not required and is out of scope unless the rest of the brief says otherwise.

Also out of scope unless the brief requires it: production hosting, a mobile app, and analytics dashboards.
