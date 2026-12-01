
import random
import re
import shutil
import sqlite3
from datetime import date, timedelta, datetime
from pathlib import Path

ROOT = Path.cwd()
DB_PATH = ROOT / "instance" / "film_portal.db"
APP_PATH = ROOT / "app.py"
TEMPLATE_PATH = ROOT / "templates" / "projects.html"

TARGET = 10000
MARKER = "FRAMEWORK_SYNTHETIC_V1:"
BATCH_SIZE = 250

if not DB_PATH.exists():
    raise SystemExit(f"Database not found: {DB_PATH}")

if not APP_PATH.exists() or not TEMPLATE_PATH.exists():
    raise SystemExit("Application or Projects template not found.")

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
backup_dir = ROOT / "instance" / "backups"
backup_dir.mkdir(parents=True, exist_ok=True)

# 1. Back up the live SQLite database safely.
backup_path = backup_dir / f"before_bulk_projects_{stamp}.db"

with sqlite3.connect(str(DB_PATH)) as source:
    with sqlite3.connect(str(backup_path)) as destination:
        source.backup(destination)
        check = destination.execute("PRAGMA integrity_check").fetchone()[0]
        if check != "ok":
            raise SystemExit(f"Backup integrity check failed: {check}")

print(f"Database backup created: {backup_path}")
print("Backup integrity: OK")

# 2. Back up application source files.
shutil.copy2(APP_PATH, ROOT / f"app.py.before_bulk_{stamp}")
shutil.copy2(TEMPLATE_PATH, ROOT / f"projects.html.before_bulk_{stamp}")

# 3. Add pagination to the Projects route.
app_source = APP_PATH.read_text()

old_route = '''        items = query.order_by(Project.created_at.desc()).all()
        return render_template("projects.html", projects=items, q=q, status=status, statuses=PROJECT_STATUSES)'''

new_route = '''        page = max(request.args.get("page", 1, type=int) or 1, 1)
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
        )'''

if old_route not in app_source:
    raise SystemExit("Could not find the original Projects route. No import performed.")

app_source = app_source.replace(old_route, new_route, 1)
APP_PATH.write_text(app_source)

# 4. Add Previous/Next navigation to the Projects template.
template = TEMPLATE_PATH.read_text()

if "{% endblock %}" not in template:
    raise SystemExit("Projects template block not found.")

pagination_html = '''
<nav style="display:flex;justify-content:space-between;align-items:center;gap:12px;padding:18px 4px;flex-wrap:wrap;">
    <span class="muted">
        Showing {{ ((page - 1) * per_page + 1) if total else 0 }}
        – {{ [page * per_page, total]|min }} of {{ total }} projects
        · Page {{ page }} of {{ pages }}
    </span>
    <div style="display:flex;gap:10px;">
        {% if page > 1 %}
        <a class="button button-secondary"
           href="{{ url_for('projects', q=q, status=status, page=page-1) }}">← Previous</a>
        {% endif %}
        {% if page < pages %}
        <a class="button button-secondary"
           href="{{ url_for('projects', q=q, status=status, page=page+1) }}">Next →</a>
        {% endif %}
    </div>
</nav>
'''

before, after = template.rsplit("{% endblock %}", 1)
if "Page {{ page }} of {{ pages }}" not in template:
    template = before + pagination_html + "{% endblock %}" + after
    TEMPLATE_PATH.write_text(template)

# 5. Import the actual application models.
from app import app
from extensions import db
from models import Project

adjectives = [
    "Amber", "Silver", "Crimson", "Silent", "Golden",
    "Midnight", "Hidden", "Distant", "Electric", "Velvet",
    "Broken", "Northern", "Forgotten", "Infinite", "Winter",
    "Neon", "Wild", "Fading", "Secret", "Endless"
]

subjects = [
    "Horizon", "Lantern", "Promise", "Echo", "Voyage",
    "Mirage", "Harbour", "Compass", "Orchid", "Rebellion",
    "Memory", "Starlight", "Crossroads", "Blueprint", "River",
    "Signal", "Garden", "Crown", "Tide", "Dream"
]

genres = [
    "Drama", "Thriller", "Science Fiction", "Documentary",
    "Romance", "Comedy", "Mystery", "Adventure",
    "Historical Drama", "Fantasy", "Crime", "Family",
    "Horror", "Action", "Musical", "Animation"
]

locations = [
    "Chennai, India", "Mumbai, India", "Hyderabad, India",
    "Bengaluru, India", "Kochi, India", "Pune, India",
    "Jaipur, India", "Delhi, India", "Goa, India",
    "Kolkata, India", "Coimbatore, India", "Mysuru, India",
    "Visakhapatnam, India", "New Delhi, India"
]

themes = [
    "a family confronting an unexpected turning point",
    "a community rebuilding after a difficult season",
    "an ambitious journey shaped by friendship and courage",
    "a mystery that changes the lives of several characters",
    "a young filmmaker discovering an untold local story",
    "a team pursuing an extraordinary creative vision",
    "a personal journey through memory, identity and hope",
    "a city adapting to a rapidly changing future",
    "a difficult decision with consequences across generations",
    "an unexpected discovery that brings people together"
]

statuses = [
    "Planning",
    "Planning",
    "Planning",
    "In Production",
    "In Production",
    "Post Production",
    "Completed"
]

rng = random.Random(20261126)

with app.app_context():

    # Confirm that the Flask application uses the database we backed up.
    actual_db = Path(db.engine.url.database).resolve()

    if actual_db != DB_PATH.resolve():
        raise SystemExit(
            f"Database mismatch. Script: {DB_PATH.resolve()} "
            f"Application: {actual_db}. Import cancelled."
        )

    initial_total = Project.query.count()
    print(f"Existing project records: {initial_total}")

    # Find records previously generated by this script.
    previous = Project.query.filter(
        Project.description.like(f"%{MARKER}%")
    ).all()

    imported_ids = set()

    for project in previous:
        match = re.search(
            re.escape(MARKER) + r"(\d{5})",
            project.description or ""
        )
        if match:
            imported_ids.add(int(match.group(1)))

    print(f"Previously imported synthetic projects: {len(imported_ids)}")

    batch = []
    inserted = 0

    for number in range(1, TARGET + 1):

        if number in imported_ids:
            continue

        adjective = rng.choice(adjectives)
        subject = rng.choice(subjects)
        genre = rng.choice(genres)
        location = rng.choice(locations)

        title = (
            f"{adjective} {subject} "
            f"Production FW26-{number:05d}"
        )

        director = f"Synthetic Director {number:05d}"
        producer = f"Synthetic Producer {number:05d}"

        budget = rng.randrange(5, 501) * 100000

        start = date(2026, 1, 1) + timedelta(
            days=rng.randrange(0, 730)
        )
        completion = start + timedelta(
            days=rng.randrange(30, 241)
        )

        status = rng.choice(statuses)
        theme = rng.choice(themes)

        description = f"""SYNTHETIC FILM PRODUCTION PROJECT

Project reference: FW26-{number:05d}
Genre: {genre}
Director: {director}
Producer: {producer}
Estimated budget: INR {budget:,}
Production location: {location}
Planned production start: {start.isoformat()}
Target completion: {completion.isoformat()}
Production status: {status}

PROJECT SYNOPSIS:
This original fictional production explores {theme}.
The creative team will develop the screenplay, prepare
storyboards, coordinate production activities, manage
production assets and complete editorial review.

PRODUCTION WORKFLOW:
1. Concept development and screenplay planning.
2. Storyboard and creative asset preparation.
3. Production scheduling and coordination.
4. Production review and feedback.
5. Editing, post-production and final approval.

DATA NOTICE:
All project information and personnel names in this
record are synthetically generated for an academic
cloud-computing demonstration. They do not represent
real productions, people or financial commitments.

[{MARKER}{number:05d}]"""

        batch.append(
            Project(
                name=title,
                description=description,
                status=status
            )
        )

        if len(batch) >= BATCH_SIZE:
            db.session.add_all(batch)
            db.session.commit()
            inserted += len(batch)
            batch.clear()
            print(f"Imported: {inserted}")

    if batch:
        db.session.add_all(batch)
        db.session.commit()
        inserted += len(batch)

    db.session.expire_all()

    final_total = Project.query.count()
    generated_total = Project.query.filter(
        Project.description.like(f"%{MARKER}%")
    ).count()

    print("\n========== IMPORT COMPLETE ==========")
    print(f"New records inserted this run: {inserted}")
    print(f"Synthetic projects in database: {generated_total}")
    print(f"Total projects in database: {final_total}")
    print(f"Database backup: {backup_path}")

    if generated_total != TARGET:
        print("WARNING: Synthetic project count is not yet 10,000.")
    else:
        print("SUCCESS: All 10,000 synthetic projects are present.")

    print("=====================================")
