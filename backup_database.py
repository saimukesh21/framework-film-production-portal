"""Create a consistent SQLite backup using SQLite's online backup API."""
from pathlib import Path
from datetime import datetime
import sqlite3
from app import app

def main():
    uri=app.config["SQLALCHEMY_DATABASE_URI"]
    if not uri.startswith("sqlite:///"):
        raise SystemExit("This backup helper is for SQLite. Use your managed database backup process for other engines.")
    raw=uri.replace("sqlite:///","",1)
    candidate=Path(raw)
    source_path=candidate if candidate.is_absolute() else Path(app.instance_path)/candidate
    if not source_path.exists():
        raise SystemExit(f"Database not found: {source_path}")
    backup_dir=source_path.parent/"backups"; backup_dir.mkdir(parents=True,exist_ok=True)
    target_path=backup_dir/f"film_portal_{datetime.now():%Y%m%d_%H%M%S}.db"
    src=sqlite3.connect(str(source_path)); dst=sqlite3.connect(str(target_path))
    src.backup(dst); dst.close(); src.close()
    print(f"Backup created: {target_path}")
if __name__=="__main__":
    main()
