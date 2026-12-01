# FRAMEWORK — Film Production Management Portal

A Flask-based production workspace for projects, media assets, reviews, team access, activity, notifications and reporting.

## Important preservation notes

- The included `instance/film_portal.db` is a copy of the database supplied for this upgrade.
- The existing Admin, user, project and asset database rows are retained.
- The original three model tables keep their existing names and columns: `user`, `project`, `asset`.
- The additive migration script first creates a SQLite backup, checks database integrity, then calls SQLAlchemy `create_all()` to add only missing tables.
- No application, migration or test code drops database tables.
- The supplied database references one uploaded PNG whose physical file was not present in the supplied ZIP. Its database record is preserved; restore the original binary from your own upload backup to `uploads/assets/` using its stored filename if you have it.

## Windows CMD — first run

Open CMD in this folder.

```cmd
python -m venv venv
venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
copy .env.example .env
```

Set a unique secret in `.env`. Do not share it or commit `.env`.

Then run the safe additive setup:

```cmd
python migrate_additive.py
```

The script creates a timestamped backup under `instance\backups\` before adding the new tables. It does not reset the existing Admin password or recreate existing users.

Start the application:

```cmd
python app.py
```

Open `http://127.0.0.1:5000`.

Check `http://127.0.0.1:5000/health`.

## Existing Admin account

The database copy retains the existing Admin account. Sign in with the password you already used for that account. This project does not print, reset or expose the password hash.

If you do not know the password, stop and request a deliberate password-reset procedure after backing up the database.

## Roles

| Role | Main access |
|---|---|
| Admin | Full administration, user roles, settings, project and asset deletion |
| Production Manager | Project operations, asset operations, reviews, reports and activity |
| Coordinator | Project creation/editing, asset uploads, review submissions and project assignments |
| Reviewer | Review queue and review decisions |
| Viewer | Read-only workspace access |

## Implemented modules

1. Dashboard
2. Authentication and role checks
3. Project management and project team assignments
4. Asset upload, download and deletion
5. Review and approval / changes-requested workflow
6. Team management
7. Activity log
8. Per-user notifications
9. Global search
10. Reports and CSV export
11. Application workspace settings
12. CSRF protection, upload checks, security headers and login throttling
13. Health endpoint and database backup helper

## Database safety

Run a backup at any time:

```cmd
python backup_database.py
```

The app does not automatically create or migrate tables at import time. Run `python migrate_additive.py` after taking a backup whenever you install this upgraded version into a new copy.

Do not manually delete files under `instance\` or `uploads\`.

## Tests

```cmd
pytest -q
```

The tests use a separate temporary database that is automatically discarded by the test runner.

## Production environment

Do not run Flask's development server or `debug=True` in production. Configure a long random `SECRET_KEY`, a production database URL, HTTPS, secure cookies and a production WSGI server.

Example Linux/Gunicorn command:

```bash
gunicorn --workers 2 --bind 0.0.0.0:8000 wsgi:app
```

For Windows local development, use `python app.py`; Gunicorn is intended for Linux deployment.

## OCI deployment preparation — Hyderabad

Target OCI region: `ap-hyderabad-1` (Hyderabad). This package does not create cloud resources.

Before provisioning, verify the tenancy's region subscription, current Always Free eligibility, service limits, available shapes/capacity and current prices in the OCI Console and official pricing pages. Always Free eligibility and capacity are not guaranteed for every tenancy or region.

Suggested production layout:
- OCI Compute for the Flask WSGI application.
- VCN with public load-balancer / ingress tier and private application tier where the selected architecture supports it.
- Network Security Groups with only required ingress and egress.
- OCI Object Storage for production asset binaries; use a private bucket and instance/resource principal rather than embedded API keys.
- Managed database or carefully backed-up database storage. SQLite is suitable for this local starter, not recommended for concurrent multi-instance production.
- HTTPS termination, secure environment variables, log rotation, monitoring and tested restore procedures.
- No secrets in source control, templates, logs or image metadata.

Do not provision anything until cost, region, quota, network exposure and backup/restore plans are reviewed and explicitly approved.


## Production-readiness boundaries

This is a functional local application build, not yet a hardened public production service. Before real studio use:
- Implement and test the OCI Object Storage adapter; current asset storage is local disk.
- Move from SQLite to a production database for concurrent multi-user workloads.
- Add malware scanning and deeper media/document validation to uploads.
- Add password reset / account recovery and persistent rate limiting.
- Configure HTTPS, reverse proxy, secrets management, monitoring and backup retention.
- Test access rules with each role and run a security review using representative user accounts.
