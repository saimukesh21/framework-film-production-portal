import argparse
import io
import sys
from pathlib import Path

from app import app
from extensions import db
from models import Project, Asset, User
from oci_storage import get_client, get_bucket_settings

PREFIX = "framework-generated/"
BATCH_SIZE = 25

def make_document(project):
    content = f"""FRAMEWORK - SYNTHETIC PRODUCTION ASSET
======================================

Project: {project.name}
Project database ID: {project.id}
Status: {project.status}

{project.description or "No project description available."}

ASSET NOTICE
------------
This is an original, synthetically generated demonstration document.
It contains no real film production material or personal information.
Created for an academic Oracle Cloud Infrastructure project.

Storage: Private OCI Object Storage
Asset type: Production brief
"""
    return content.encode("utf-8")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute", action="store_true",
                        help="Actually upload and create database records")
    parser.add_argument("--limit", type=int, default=0,
                        help="Maximum projects to process; 0 means all")
    args = parser.parse_args()

    with app.app_context():
        admin = db.session.get(User, 1)
        if not admin or admin.role != "Admin":
            raise RuntimeError("Expected Admin user ID 1 was not found.")

        project_ids = [
            row[0] for row in
            db.session.query(Project.id)
            .filter(Project.description.like("%FRAMEWORK_SYNTHETIC_V1:%"))
            .order_by(Project.id)
            .all()
        ]

        missing_ids = [
            pid for pid in project_ids
            if not Asset.query.filter_by(project_id=pid).first()
        ]

        if args.limit:
            if args.limit < 1:
                raise ValueError("--limit must be positive")
            missing_ids = missing_ids[:args.limit]

        print("Generated projects:", len(project_ids))
        print("Projects needing assets:", len(missing_ids))
        print("Mode:", "UPLOAD" if args.execute else "DRY RUN")

        if not missing_ids:
            print("Nothing to do.")
            return

        estimated_bytes = 0
        for pid in missing_ids:
            project = db.session.get(Project, pid)
            estimated_bytes += len(make_document(project))

        print("Estimated new storage (MB):",
              round(estimated_bytes / (1024 * 1024), 2))

        if not args.execute:
            print("\nDRY RUN ONLY: no cloud objects or database rows created.")
            print("Review the estimate before running with --execute.")
            return

        client = get_client()
        namespace, bucket = get_bucket_settings()
        completed = 0
        batch_count = 0

        for pid in missing_ids:
            project = db.session.get(Project, pid)
            if not project:
                continue

            document = make_document(project)
            object_name = f"{PREFIX}project-{pid}-production-brief.txt"
            original_name = (
                f"{project.name.replace('/', '-')[:100]}-production-brief.txt"
            )

            # If an earlier interrupted run uploaded this object,
            # reuse it rather than creating another object.
            try:
                client.head_object(
                    namespace_name=namespace,
                    bucket_name=bucket,
                    object_name=object_name
                )
            except Exception as exc:
                if getattr(exc, "status", None) != 404:
                    raise

                client.put_object(
                    namespace_name=namespace,
                    bucket_name=bucket,
                    object_name=object_name,
                    put_object_body=io.BytesIO(document),
                    content_type="text/plain; charset=utf-8"
                )

            asset = Asset(
                original_filename=original_name,
                stored_filename=object_name,
                file_type="txt",
                file_size=len(document),
                project_id=project.id,
                uploaded_by_id=admin.id
            )
            db.session.add(asset)
            batch_count += 1
            completed += 1

            if batch_count >= BATCH_SIZE:
                db.session.commit()
                batch_count = 0
                print(f"Progress: {completed}/{len(missing_ids)}")

        if batch_count:
            db.session.commit()

        print("\nUPLOAD COMPLETE")
        print("New asset records:", completed)
        print("Existing assets were preserved.")

if __name__ == "__main__":
    try:
        main()
    except Exception:
        db.session.rollback()
        raise
