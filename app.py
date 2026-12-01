import os, uuid, mimetypes, logging
import tempfile
from io import BytesIO
from urllib.parse import urlparse, urljoin
from dotenv import load_dotenv
load_dotenv()
from pathlib import Path
from datetime import datetime, timedelta
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, flash, abort, send_file, jsonify, make_response
from flask_login import login_user, logout_user, login_required, current_user
from werkzeug.utils import secure_filename
from sqlalchemy import or_, func
from config import Config
from extensions import db, login_manager, csrf
from models import User, Project, Asset, ProjectMember, Review, ActivityLog, Notification, AppSetting
from oci_storage import upload_file, download_file, get_client, get_bucket_settings

ROLES = ["Admin", "Production Manager", "Coordinator", "Reviewer", "Viewer"]
PROJECT_STATUSES = ["Planning", "In Production", "Post Production", "Completed"]
REVIEW_STATUSES = ["Pending", "Approved", "Changes Requested"]
ALLOWED_EXTENSIONS = {"png","jpg","jpeg","gif","webp","mp4","mov","avi","mkv","pdf","doc","docx","txt","csv","xlsx"}
LOGIN_ATTEMPTS = {}

def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)
    app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024
    Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)
    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        try:
            return db.session.get(User, int(user_id))
        except (TypeError, ValueError):
            return None

    def roles_required(*allowed):
        def decorator(fn):
            @wraps(fn)
            @login_required
            def wrapped(*args, **kwargs):
                if current_user.role not in allowed:
                    abort(403)
                return fn(*args, **kwargs)
            return wrapped
        return decorator

    def log_activity(action, entity_type, entity_id=None, details=""):
        db.session.add(ActivityLog(actor_id=current_user.id if current_user.is_authenticated else None,
                                   action=action, entity_type=entity_type, entity_id=entity_id, details=details[:2000]))

    def notify_users(user_ids, message, target_url):
        for uid in set(user_ids):
            if uid and (not current_user.is_authenticated or uid != current_user.id):
                db.session.add(Notification(user_id=uid, message=message[:500], target_url=target_url))

    def notify_roles(roles, message, target_url):
        ids = [u.id for u in User.query.filter(User.role.in_(roles)).all()]
        notify_users(ids, message, target_url)

    def allowed_file(filename):
        return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

    def signature_ok(path, ext):
        with open(path, "rb") as f:
            head = f.read(32)
        checks = {
            "png": head.startswith(b"\x89PNG\r\n\x1a\n"),
            "jpg": head.startswith(b"\xff\xd8\xff"),
            "jpeg": head.startswith(b"\xff\xd8\xff"),
            "gif": head.startswith((b"GIF87a", b"GIF89a")),
            "webp": head.startswith(b"RIFF") and head[8:12] == b"WEBP",
            "pdf": head.startswith(b"%PDF"),
            "mp4": b"ftyp" in head[:16],
            "mov": b"ftyp" in head[:16] or b"moov" in head[:16],
            "avi": head.startswith(b"RIFF") and b"AVI " in head[:16],
            "mkv": head.startswith(b"\x1aE\xdf\xa3"),
            "docx": head.startswith(b"PK"),
            "xlsx": head.startswith(b"PK"),
            "doc": head.startswith(b"\xd0\xcf\x11\xe0"),
        }
        if ext in checks:
            return checks[ext]
        return b"\x00" not in head

    def human_size(size):
        for unit in ["B","KB","MB","GB"]:
            if size < 1024 or unit == "GB":
                return f"{size:.1f} {unit}" if unit != "B" else f"{size} B"
            size /= 1024

    @app.context_processor
    def inject_layout_data():
        unread = 0
        if current_user.is_authenticated:
            try:
                unread = Notification.query.filter_by(user_id=current_user.id, read_at=None).count()
            except Exception:
                unread = 0
        workspace = {"workspace_name": "FRAMEWORK", "workspace_tagline": "FILM PRODUCTION"}
        try:
            workspace.update({x.setting_key: x.setting_value for x in AppSetting.query.filter(
                AppSetting.setting_key.in_(["workspace_name", "workspace_tagline"])
            ).all()})
        except Exception:
            pass
        return {"unread_notifications": unread, "human_size": human_size, "app_roles": ROLES,
                "workspace_name": workspace.get("workspace_name") or "FRAMEWORK",
                "workspace_tagline": workspace.get("workspace_tagline") or "FILM PRODUCTION"}

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        response.headers.setdefault("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self';")
        return response

    @app.route("/")
    def home():
        return redirect(url_for("dashboard")) if current_user.is_authenticated else render_template("index.html")

    @app.route("/login", methods=["GET","POST"])
    def login():
        if current_user.is_authenticated:
            return redirect(url_for("dashboard"))
        if request.method == "POST":
            email = request.form.get("email","").strip().lower()
            password = request.form.get("password","")
            key = f"{request.remote_addr}:{email}"
            attempts, until = LOGIN_ATTEMPTS.get(key, (0, datetime.utcnow()))
            if until > datetime.utcnow():
                flash("Too many sign-in attempts. Please wait 15 minutes.", "error")
            else:
                user = User.query.filter(func.lower(User.email) == email).first()
                if user and user.check_password(password):
                    LOGIN_ATTEMPTS.pop(key, None)
                    login_user(user)
                    flash(f"Welcome back, {user.name}.", "success")
                    next_url = request.args.get("next", "")
                    host_url = urlparse(request.host_url)
                    target_url = urlparse(urljoin(request.host_url, next_url))
                    if target_url.scheme in ("http", "https") and host_url.netloc == target_url.netloc:
                        return redirect(target_url.geturl())
                    return redirect(url_for("dashboard"))
                attempts += 1
                LOGIN_ATTEMPTS[key] = (attempts, datetime.utcnow() + timedelta(minutes=15) if attempts >= 5 else datetime.min)
                flash("Invalid email or password.", "error")
        return render_template("login.html")

    @app.post("/logout")
    @login_required
    def logout():
        logout_user()
        flash("You have signed out.", "success")
        return redirect(url_for("login"))

    @app.route("/dashboard")
    @login_required
    def dashboard():
        stats = {
            "projects": Project.query.count(),
            "assets": Asset.query.count(),
            "pending": Review.query.filter_by(status="Pending").count(),
            "approved": Review.query.filter_by(status="Approved").count(),
            "team": User.query.count()
        }
        recent_projects = Project.query.order_by(Project.created_at.desc()).limit(5).all()
        recent_activity = ActivityLog.query.order_by(ActivityLog.created_at.desc()).limit(7).all()
        pending_reviews = Review.query.filter_by(status="Pending").order_by(Review.created_at.desc()).limit(5).all()
        return render_template("dashboard.html", stats=stats, projects=recent_projects,
                               activity=recent_activity, pending_reviews=pending_reviews)

    @app.route("/projects")
    @login_required
    def projects():
        q = request.args.get("q","").strip()
        status = request.args.get("status","")
        query = Project.query
        if q:
            query = query.filter(or_(Project.name.ilike(f"%{q}%"), Project.description.ilike(f"%{q}%")))
        if status in PROJECT_STATUSES:
            query = query.filter_by(status=status)
        page = max(request.args.get("page", 1, type=int) or 1, 1)
        per_page = 25
        total = query.count()
        pages = max((total + per_page - 1) // per_page, 1)
        page = min(page, pages)
        items = query.order_by(Project.created_at.desc()).offset((page - 1) * per_page).limit(per_page).all()
        return render_template(
            "projects.html",
            projects=items,
            q=q,
            status=status,
            statuses=PROJECT_STATUSES,
            page=page,
            pages=pages,
            total=total,
            per_page=per_page
        )

    @app.route("/projects/create", methods=["GET","POST"])
    @roles_required("Admin","Production Manager","Coordinator")
    def create_project():
        if request.method == "POST":
            name = request.form.get("name","").strip()
            status = request.form.get("status","Planning")
            description = request.form.get("description","").strip()
            if not name or len(name) > 150:
                flash("Enter a project name of up to 150 characters.", "error")
            elif status not in PROJECT_STATUSES:
                abort(400)
            else:
                p = Project(name=name, description=description, status=status)
                db.session.add(p); db.session.flush()
                log_activity("Created project","Project",p.id,p.name)
                db.session.commit()
                flash("Project created.", "success")
                return redirect(url_for("project_detail", project_id=p.id))
        setting = AppSetting.query.filter_by(setting_key="default_project_status").first()
        default_status = setting.setting_value if setting and setting.setting_value in PROJECT_STATUSES else "Planning"
        return render_template("project_form.html", project=None, statuses=PROJECT_STATUSES, default_status=default_status)

    @app.route("/projects/<int:project_id>")
    @login_required
    def project_detail(project_id):
        project = db.get_or_404(Project, project_id)
        members = ProjectMember.query.filter_by(project_id=project.id).all()
        return render_template("project_detail.html", project=project, members=members,
                               users=User.query.order_by(User.name).all())

    @app.route("/projects/<int:project_id>/edit", methods=["GET","POST"])
    @roles_required("Admin","Production Manager","Coordinator")
    def edit_project(project_id):
        project = db.get_or_404(Project, project_id)
        if request.method == "POST":
            name = request.form.get("name","").strip()
            status = request.form.get("status","")
            if not name or len(name) > 150 or status not in PROJECT_STATUSES:
                flash("Check the project name and status.", "error")
            else:
                project.name=name; project.description=request.form.get("description","").strip(); project.status=status
                log_activity("Updated project","Project",project.id,project.name)
                db.session.commit()
                flash("Project updated.", "success")
                return redirect(url_for("project_detail", project_id=project.id))
        return render_template("project_form.html", project=project, statuses=PROJECT_STATUSES)

    @app.post("/projects/<int:project_id>/delete")
    @roles_required("Admin")
    def delete_project(project_id):
        project = db.get_or_404(Project, project_id)
        if project.assets:
            flash("This project still contains assets. Remove or archive those assets first; no records were deleted.", "error")
            return redirect(url_for("project_detail", project_id=project.id))
        name, pid = project.name, project.id
        db.session.delete(project)
        log_activity("Deleted project","Project",pid,name)
        db.session.commit()
        flash("Project deleted.", "success")
        return redirect(url_for("projects"))

    @app.post("/projects/<int:project_id>/members")
    @roles_required("Admin","Production Manager","Coordinator")
    def assign_project_member(project_id):
        project = db.get_or_404(Project, project_id)
        user = db.get_or_404(User, request.form.get("user_id", type=int))
        if not ProjectMember.query.filter_by(project_id=project.id,user_id=user.id).first():
            db.session.add(ProjectMember(project_id=project.id,user_id=user.id))
            log_activity("Assigned team member","Project",project.id,user.name)
            notify_users([user.id], f"You were assigned to project: {project.name}", url_for("project_detail",project_id=project.id))
            db.session.commit()
            flash("Team member assigned.", "success")
        return redirect(url_for("project_detail", project_id=project.id))

    @app.post("/projects/<int:project_id>/members/<int:member_id>/remove")
    @roles_required("Admin","Production Manager","Coordinator")
    def remove_project_member(project_id, member_id):
        project = db.get_or_404(Project, project_id)
        membership = db.get_or_404(ProjectMember, member_id)
        if membership.project_id != project.id:
            abort(404)
        db.session.delete(membership)
        log_activity("Removed team member","Project",project.id,membership.user.name)
        db.session.commit()
        flash("Team member removed from project.", "success")
        return redirect(url_for("project_detail", project_id=project.id))

    @app.route("/assets")
    @login_required
    def assets():
        q = request.args.get("q", "").strip()
        project_id = request.args.get("project_id", type=int)
        page = max(request.args.get("page", 1, type=int) or 1, 1)
        per_page = 25

        query = Asset.query
        if q:
            query = query.filter(Asset.original_filename.ilike(f"%{q}%"))
        if project_id:
            query = query.filter_by(project_id=project_id)

        total = query.count()
        pages = max((total + per_page - 1) // per_page, 1)
        page = min(page, pages)

        items = (
            query.order_by(Asset.uploaded_at.desc())
            .offset((page - 1) * per_page)
            .limit(per_page)
            .all()
        )

        missing_ids = set()
        namespace, bucket = get_bucket_settings()

        for asset in items:
            local_file = Path(app.config["UPLOAD_FOLDER"]) / asset.stored_filename
            if local_file.is_file():
                continue

            try:
                get_client().head_object(
                    namespace_name=namespace,
                    bucket_name=bucket,
                    object_name=asset.stored_filename
                )
            except Exception as exc:
                if getattr(exc, "status", None) == 404:
                    missing_ids.add(asset.id)
                else:
                    app.logger.warning(
                        "Could not verify cloud asset %s: %s",
                        asset.id, exc
                    )

        reviewers = User.query.filter(
            User.role.in_(["Admin", "Production Manager", "Reviewer"])
        ).order_by(User.name).all()

        return render_template(
            "assets.html",
            assets=items,
            q=q,
            selected_project=project_id,
            missing_ids=missing_ids,
            reviewers=reviewers,
            page=page,
            pages=pages,
            total=total
        )

    @app.post("/assets/upload")
    @roles_required("Admin", "Production Manager", "Coordinator")
    def upload_asset():
        uploaded = request.files.get("file")
        project_id = request.form.get("project_id", type=int)
        project = db.session.get(Project, project_id) if project_id else None

        if not uploaded or not uploaded.filename or not project:
            flash("Choose a file and a valid project.", "error")
            return redirect(url_for("assets"))

        original = secure_filename(uploaded.filename)
        if not original or not allowed_file(original):
            flash("That file extension is not allowed.", "error")
            return redirect(url_for("assets"))

        ext = original.rsplit(".", 1)[1].lower()
        stored = f"{uuid.uuid4().hex}.{ext}"
        temp_path = None

        try:
            # Stage locally for content-signature validation, then upload to private OCI.
            with tempfile.NamedTemporaryFile(
                prefix=".oci-upload-",
                suffix=f".{ext}",
                dir=app.config["UPLOAD_FOLDER"],
                delete=False
            ) as temp_file:
                temp_path = Path(temp_file.name)

            uploaded.save(temp_path)
            size = temp_path.stat().st_size

            if size == 0 or not signature_ok(temp_path, ext):
                flash("The file is empty or its content does not match its extension.", "error")
                return redirect(url_for("assets"))

            content_type = mimetypes.guess_type(original)[0]
            upload_file(temp_path, stored, content_type)

            asset = Asset(
                original_filename=original,
                stored_filename=stored,
                file_type=ext,
                file_size=size,
                project_id=project.id,
                uploaded_by_id=current_user.id
            )
            db.session.add(asset)
            db.session.flush()

            log_activity("Uploaded asset", "Asset", asset.id, original)
            notify_roles(
                ["Admin", "Production Manager"],
                f"New asset uploaded: {original}",
                url_for("assets")
            )
            db.session.commit()
            flash("Asset uploaded successfully to private OCI Object Storage.", "success")

        except Exception:
            db.session.rollback()
            app.logger.exception("OCI asset upload failed")
            flash("Upload failed. Check the application log and try again.", "error")

        finally:
            if temp_path:
                temp_path.unlink(missing_ok=True)

        return redirect(url_for("assets"))

    @app.route("/assets/<int:asset_id>/download")
    @login_required
    def download_asset(asset_id):
        asset = db.get_or_404(Asset, asset_id)
        path = Path(app.config["UPLOAD_FOLDER"]) / asset.stored_filename

        # Preserve access to assets uploaded before OCI integration.
        if path.is_file():
            return send_file(
                path,
                as_attachment=True,
                download_name=asset.original_filename
            )

        try:
            content = download_file(asset.stored_filename)
            return send_file(
                BytesIO(content),
                as_attachment=True,
                download_name=asset.original_filename,
                mimetype=mimetypes.guess_type(asset.original_filename)[0]
                        or "application/octet-stream"
            )
        except Exception:
            app.logger.exception("OCI asset download failed: %s", asset.stored_filename)
            flash("The asset could not be retrieved from storage. Contact an administrator.", "error")
            return redirect(url_for("assets"))

    @app.post("/assets/<int:asset_id>/delete")
    @roles_required("Admin", "Production Manager")
    def delete_asset(asset_id):
        asset = db.get_or_404(Asset, asset_id)

        if Review.query.filter_by(asset_id=asset.id).first():
            flash(
                "This asset has review history. It cannot be hard-deleted because the approval audit trail must be preserved.",
                "error"
            )
            return redirect(url_for("assets"))

        path = Path(app.config["UPLOAD_FOLDER"]) / asset.stored_filename

        # Do not remove cloud metadata while leaving its private object behind.
        if not path.is_file():
            flash(
                "This asset is not stored locally. Cloud asset deletion is not enabled.",
                "warning"
            )
            return redirect(url_for("assets"))

        aid, filename = asset.id, asset.original_filename
        db.session.delete(asset)
        log_activity("Deleted asset", "Asset", aid, filename)
        db.session.commit()

        try:
            path.unlink(missing_ok=True)
        except OSError:
            app.logger.exception("Asset binary could not be removed: %s", path)
            flash("Asset record deleted, but its stored file could not be removed.", "warning")
            return redirect(url_for("assets"))

        flash("Asset deleted.", "success")
        return redirect(url_for("assets"))

    @app.route("/reviews")
    @login_required
    def review_queue():
        status = request.args.get("status","")
        query = Review.query
        if status in REVIEW_STATUSES:
            query = query.filter_by(status=status)
        reviews = query.order_by(Review.created_at.desc()).limit(250).all()
        return render_template("reviews.html", reviews=reviews, status=status, statuses=REVIEW_STATUSES)

    @app.post("/assets/<int:asset_id>/reviews")
    @roles_required("Admin","Production Manager","Coordinator")
    def submit_review(asset_id):
        asset = db.get_or_404(Asset,asset_id)
        reviewer_id = request.form.get("reviewer_id",type=int)
        reviewer = db.session.get(User,reviewer_id) if reviewer_id else None
        if reviewer and reviewer.role not in ["Admin","Production Manager","Reviewer"]:
            flash("Choose a reviewer, production manager or admin.", "error")
            return redirect(url_for("assets"))
        review = Review(asset_id=asset.id,submitted_by_id=current_user.id,reviewer_id=reviewer.id if reviewer else None,
                        status="Pending",comment=request.form.get("comment","").strip())
        db.session.add(review); db.session.flush()
        log_activity("Submitted asset for review","Review",review.id,asset.original_filename)
        targets = [reviewer.id] if reviewer else [u.id for u in User.query.filter(User.role.in_(["Admin","Production Manager","Reviewer"])).all()]
        notify_users(targets,f"Review requested for {asset.original_filename}",url_for("review_queue"))
        db.session.commit()
        flash("Asset submitted for review.", "success")
        return redirect(url_for("review_queue"))

    @app.post("/reviews/<int:review_id>/decision")
    @roles_required("Admin","Production Manager","Reviewer")
    def review_decision(review_id):
        review = db.get_or_404(Review,review_id)
        if review.status != "Pending":
            flash("This review has already been decided.", "warning")
            return redirect(url_for("review_queue"))
        if review.reviewer_id and current_user.role == "Reviewer" and review.reviewer_id != current_user.id:
            abort(403)
        decision = request.form.get("decision","")
        if decision not in ["Approved","Changes Requested"]:
            abort(400)
        review.status=decision
        review.comment=request.form.get("comment","").strip() or review.comment
        review.reviewer_id=review.reviewer_id or current_user.id
        review.reviewed_at=datetime.utcnow()
        log_activity(f"Review {decision.lower()}","Review",review.id,review.asset.original_filename)
        notify_users([review.submitter.id,review.asset.uploader.id],
                     f"{review.asset.original_filename}: {decision}",url_for("assets"))
        db.session.commit()
        flash(f"Review marked: {decision}.","success")
        return redirect(url_for("review_queue"))

    @app.route("/team")
    @roles_required("Admin","Production Manager")
    def team():
        users = User.query.order_by(User.name).all()
        return render_template("team.html",users=users)

    @app.post("/team/create")
    @roles_required("Admin")
    def create_user():
        name=request.form.get("name","").strip()
        email=request.form.get("email","").strip().lower()
        password=request.form.get("password","")
        role=request.form.get("role","")
        if not name or not email or "@" not in email or len(password)<12 or role not in ROLES:
            flash("Provide a name, valid email, role and password of at least 12 characters.","error")
        elif User.query.filter(func.lower(User.email)==email).first():
            flash("An account with that email already exists.","error")
        else:
            user=User(name=name,email=email,role=role); user.set_password(password)
            db.session.add(user); db.session.flush()
            log_activity("Created team account","User",user.id,f"{name} ({role})")
            notify_users([user.id],"Your FRAMEWORK account has been created.",url_for("dashboard"))
            db.session.commit()
            flash("Team account created.","success")
        return redirect(url_for("team"))

    @app.post("/team/<int:user_id>/role")
    @roles_required("Admin")
    def update_user_role(user_id):
        user=db.get_or_404(User,user_id); role=request.form.get("role","")
        if role not in ROLES:
            abort(400)
        if user.role=="Admin" and role!="Admin" and User.query.filter_by(role="Admin").count()<=1:
            flash("The last Admin account cannot be demoted.","error")
        else:
            old=user.role; user.role=role
            log_activity("Changed user role","User",user.id,f"{old} → {role}")
            db.session.commit(); flash("Role updated.","success")
        return redirect(url_for("team"))

    @app.post("/team/<int:user_id>/delete")
    @roles_required("Admin")
    def delete_user(user_id):
        user=db.get_or_404(User,user_id)
        if user.id==current_user.id:
            flash("You cannot delete your own signed-in account.","error")
        elif user.role=="Admin" and User.query.filter_by(role="Admin").count()<=1:
            flash("The last Admin account cannot be deleted.","error")
        elif Asset.query.filter_by(uploaded_by_id=user.id).first():
            flash("This user has uploaded assets. Reassign or archive those records before deleting the account.","error")
        elif Review.query.filter_by(submitted_by_id=user.id).first():
            flash("This user submitted review records. Preserve the account to protect review history.","error")
        else:
            uid,name=user.id,user.name
            ProjectMember.query.filter_by(user_id=user.id).delete(synchronize_session=False)
            Review.query.filter_by(reviewer_id=user.id).update({"reviewer_id": None}, synchronize_session=False)
            Notification.query.filter_by(user_id=user.id).delete(synchronize_session=False)
            db.session.delete(user)
            log_activity("Deleted team account","User",uid,name)
            db.session.commit(); flash("Team account deleted.","success")
        return redirect(url_for("team"))

    @app.route("/activity")
    @roles_required("Admin","Production Manager")
    def activity():
        logs=ActivityLog.query.order_by(ActivityLog.created_at.desc()).limit(300).all()
        return render_template("activity.html",logs=logs)

    @app.route("/notifications")
    @login_required
    def notifications():
        items=Notification.query.filter_by(user_id=current_user.id).order_by(Notification.created_at.desc()).limit(200).all()
        return render_template("notifications.html",notifications=items)

    @app.post("/notifications/<int:notification_id>/read")
    @login_required
    def mark_notification_read(notification_id):
        item=db.get_or_404(Notification,notification_id)
        if item.user_id != current_user.id:
            abort(403)
        item.read_at=datetime.utcnow(); db.session.commit()
        return redirect(item.target_url or url_for("notifications"))

    @app.post("/notifications/read-all")
    @login_required
    def mark_all_read():
        Notification.query.filter_by(user_id=current_user.id,read_at=None).update({"read_at":datetime.utcnow()})
        db.session.commit(); flash("Notifications marked as read.","success")
        return redirect(url_for("notifications"))

    @app.route("/search")
    @login_required
    def global_search():
        q=request.args.get("q","").strip()
        projects_found=Project.query.filter(or_(Project.name.ilike(f"%{q}%"),Project.description.ilike(f"%{q}%"))).limit(30).all() if q else []
        assets_found=Asset.query.filter(Asset.original_filename.ilike(f"%{q}%")).limit(30).all() if q else []
        users_found=User.query.filter(or_(User.name.ilike(f"%{q}%"), User.email.ilike(f"%{q}%"))).limit(20).all() if q and current_user.role in ["Admin","Production Manager"] else []
        return render_template("search.html",q=q,projects=projects_found,assets=assets_found,users=users_found)

    @app.route("/reports")
    @roles_required("Admin","Production Manager")
    def reports():
        project_counts=dict(db.session.query(Project.status,func.count(Project.id)).group_by(Project.status).all())
        review_counts=dict(db.session.query(Review.status,func.count(Review.id)).group_by(Review.status).all())
        asset_counts=dict(db.session.query(Asset.file_type,func.count(Asset.id)).group_by(Asset.file_type).all())
        total_bytes=db.session.query(func.coalesce(func.sum(Asset.file_size),0)).scalar()
        return render_template("reports.html",project_counts=project_counts,review_counts=review_counts,
                               asset_counts=asset_counts,total_bytes=total_bytes)

    @app.route("/reports/assets.csv")
    @roles_required("Admin","Production Manager")
    def export_assets_csv():
        import csv, io
        output=io.StringIO(); writer=csv.writer(output)
        writer.writerow(["Asset ID","Filename","Project","Type","Size bytes","Uploaded by","Uploaded at"])
        for a in Asset.query.order_by(Asset.id).all():
            writer.writerow([a.id,a.original_filename,a.project.name,a.file_type,a.file_size,a.uploader.name,a.uploaded_at])
        response=make_response(output.getvalue())
        response.headers["Content-Type"]="text/csv; charset=utf-8"
        response.headers["Content-Disposition"]="attachment; filename=framework-assets-report.csv"
        return response

    @app.route("/settings",methods=["GET","POST"])
    @roles_required("Admin")
    def settings():
        if request.method=="POST":
            for key in ["workspace_name","workspace_tagline","default_project_status"]:
                value=request.form.get(key,"").strip()
                if key=="default_project_status" and value not in PROJECT_STATUSES:
                    abort(400)
                setting=AppSetting.query.filter_by(setting_key=key).first()
                if not setting:
                    setting=AppSetting(setting_key=key,setting_value=value); db.session.add(setting)
                else:
                    setting.setting_value=value
            log_activity("Updated application settings","Settings",None,"Workspace preferences")
            db.session.commit(); flash("Settings saved.","success")
            return redirect(url_for("settings"))
        values={s.setting_key:s.setting_value for s in AppSetting.query.all()}
        return render_template("settings.html",values=values,statuses=PROJECT_STATUSES)

    @app.route("/health")
    def health():
        try:
            db.session.execute(db.text("SELECT 1"))
            return jsonify(status="healthy",application="FRAMEWORK",database="connected"),200
        except Exception:
            app.logger.exception("Health check database failure")
            return jsonify(status="degraded",database="unavailable"),503

    @app.errorhandler(403)
    def forbidden(error):
        return render_template("error.html",code=403,message="You do not have permission to access this area."),403
    @app.errorhandler(404)
    def not_found(error):
        return render_template("error.html",code=404,message="The requested page or record could not be found."),404
    @app.errorhandler(413)
    def too_large(error):
        return render_template("error.html",code=413,message="The upload exceeds the 100 MB limit."),413

    return app

app = create_app()

if __name__ == "__main__":
    Config.validate()
    app.run(host="127.0.0.1",port=5000,debug=(app.config.get("ENVIRONMENT")=="development"))
