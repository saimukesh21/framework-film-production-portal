"""Safe additive database setup. Never drops or rewrites existing tables or rows."""
from pathlib import Path
from datetime import datetime
import sqlite3
from app import app
from extensions import db
from models import User, Project, Asset, ProjectMember, Review, ActivityLog, Notification, AppSetting

def configured_db_path():
    uri = app.config["SQLALCHEMY_DATABASE_URI"]
    if not uri.startswith("sqlite:///"):
        raise SystemExit("This additive helper currently supports SQLite databases only.")
    raw = uri.replace("sqlite:///", "", 1)
    path = Path(raw)
    return path if path.is_absolute() else Path(app.instance_path) / path

DB_PATH = configured_db_path()
BACKUP_DIR = DB_PATH.parent / "backups"

def main():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    if DB_PATH.exists():
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        backup = BACKUP_DIR / f"film_portal_before_additive_migration_{datetime.now():%Y%m%d_%H%M%S}.db"
        source = sqlite3.connect(str(DB_PATH))
        target = sqlite3.connect(str(backup))
        source.backup(target)
        target.close(); source.close()
        print(f"Backup created: {backup}")
        check = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
        result = check.execute("PRAGMA integrity_check").fetchone()[0]
        check.close()
        if result != "ok":
            raise SystemExit(f"Database integrity check failed: {result}")
        print("Existing database integrity: OK")
    with app.app_context():
        # create_all only creates missing tables; it does not drop tables or alter existing records.
        db.create_all()
    print("Additive setup complete. Existing User, Project and Asset records were not recreated.")

if __name__ == "__main__":
    main()
