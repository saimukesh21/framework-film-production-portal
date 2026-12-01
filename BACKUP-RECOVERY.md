# FRAMEWORK - Backup and Recovery Guide

## 1. Database
The application uses SQLite.

Database location:
instance/film_portal.db

Backup location:
instance/backups/

## 2. Create a database backup
Run from the application directory:

./venv/bin/python backup_database.py

The backup script uses SQLite's online backup API.

## 3. Verify a backup
Replace BACKUP_FILE with the backup filename:

./venv/bin/python -c "import sqlite3; c=sqlite3.connect('BACKUP_FILE'); print(c.execute('PRAGMA integrity_check').fetchone()[0]); c.close()"

Expected result:
ok

## 4. Database recovery
1. Stop the application:
   sudo systemctl stop framework.service

2. Preserve the current database:
   cp instance/film_portal.db instance/film_portal_before_recovery.db

3. Restore a verified backup:
   cp instance/backups/BACKUP_FILE instance/film_portal.db

4. Start the application:
   sudo systemctl start framework.service

5. Verify application health:
   curl http://127.0.0.1/health

Expected result:
Application status healthy and database connected.

## 5. Important precautions
- Replace BACKUP_FILE with an actual verified backup filename.
- Never delete the original backup during recovery.
- Keep database backups protected.
- This procedure covers SQLite metadata only.
- Uploaded media files are stored separately in private OCI Object Storage and require their own recovery procedure.
