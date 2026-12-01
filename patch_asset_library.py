from pathlib import Path

app_path = Path("app.py")
source = app_path.read_text()

start = source.index('    @app.route("/assets")')
end = source.index('    @app.post("/assets/upload")', start)

new_route = '''    @app.route("/assets")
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

'''

source = source[:start] + new_route + source[end:]
app_path.write_text(source)

template = r'''{% extends "base.html" %}
{% block title %}Asset library | FRAMEWORK{% endblock %}
{% block breadcrumb %}Asset library{% endblock %}

{% block content %}
<div class="page-heading">
    <div>
        <div class="eyebrow">MEDIA MANAGEMENT</div>
        <h1>Asset library</h1>
        <p>Keep every production file organised and review-ready.</p>
    </div>
    <span class="count-chip">{{ total }} ASSETS</span>
</div>

{% if current_user.role in ['Admin','Production Manager','Coordinator'] %}
<section class="panel">
    <div class="panel-head">
        <div>
            <div class="eyebrow">ADD TO WORKSPACE</div>
            <h2>Upload a production asset</h2>
        </div>
        <span class="subtle-tag">MAX 100 MB</span>
    </div>
    <form class="upload-grid" method="post"
          action="{{ url_for('upload_asset') }}" enctype="multipart/form-data">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <label>Project ID
            <input type="number" name="project_id" min="1" step="1"
                   value="{{ selected_project or '' }}" placeholder="Enter project ID" required>
        </label>
        <label class="file-input-label">Choose file
            <input type="file" name="file" required
                   accept=".png,.jpg,.jpeg,.gif,.webp,.mp4,.mov,.avi,.mkv,.pdf,.doc,.docx,.txt,.csv,.xlsx">
        </label>
        <button class="button button-gold">Upload asset ↑</button>
    </form>
    <p class="muted tiny">
        Enter a project ID from the Projects page. Images, common video formats,
        PDF, Word, text, CSV and Excel are supported.
    </p>
</section>
{% endif %}

<section class="panel">
    <form class="filter-bar" method="get">
        <input name="q" value="{{ q }}" placeholder="Search filenames">
        <input type="number" name="project_id" min="1" step="1"
               value="{{ selected_project or '' }}" placeholder="Project ID">
        <button class="button button-secondary">Filter</button>
        <a class="subtle-link" href="{{ url_for('assets') }}">Reset</a>
    </form>

    <div class="table-wrap">
        <table>
            <thead>
                <tr>
                    <th>ASSET</th>
                    <th>PROJECT</th>
                    <th>TYPE</th>
                    <th>SIZE</th>
                    <th>UPLOADED BY</th>
                    <th>STORAGE</th>
                    <th></th>
                </tr>
            </thead>
            <tbody>
            {% for a in assets %}
                <tr>
                    <td class="table-title"><span class="file-symbol">▧</span>{{ a.original_filename }}</td>
                    <td>{{ a.project.name }}</td>
                    <td><span class="type-chip">{{ a.file_type|upper }}</span></td>
                    <td>{{ human_size(a.file_size) }}</td>
                    <td>{{ a.uploader.name }}</td>
                    <td>
                        {% if a.id in missing_ids %}
                            <span class="status status-missing">Missing file</span>
                        {% else %}
                            <span class="status status-approved">Available</span>
                        {% endif %}
                    </td>
                    <td class="actions">
                        <a class="subtle-link" href="{{ url_for('download_asset',asset_id=a.id) }}">Download</a>
                        {% if current_user.role in ['Admin','Production Manager','Coordinator'] %}
                        <details class="review-details">
                            <summary>Review</summary>
                            <form method="post" action="{{ url_for('submit_review',asset_id=a.id) }}">
                                <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
                                <select name="reviewer_id">
                                    <option value="">Any reviewer</option>
                                    {% for reviewer in reviewers %}
                                    <option value="{{ reviewer.id }}">{{ reviewer.name }}</option>
                                    {% endfor %}
                                </select>
                                <input name="comment" placeholder="Review notes (optional)">
                                <button class="button button-secondary">Submit</button>
                            </form>
                        </details>
                        {% endif %}
                        {% if current_user.role in ['Admin','Production Manager'] %}
                        <form method="post" action="{{ url_for('delete_asset',asset_id=a.id) }}"
                              data-confirm="Permanently delete this asset?">
                            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
                            <button class="text-button danger">Delete</button>
                        </form>
                        {% endif %}
                    </td>
                </tr>
            {% else %}
                <tr><td colspan="7" class="empty-cell">No assets found.</td></tr>
            {% endfor %}
            </tbody>
        </table>
    </div>

    <div class="filter-bar">
        <span>Page {{ page }} of {{ pages }} · {{ total }} total assets</span>
        <div>
            {% if page > 1 %}
            <a class="button button-secondary"
               href="{{ url_for('assets',page=page-1,q=q,project_id=selected_project) }}">Previous</a>
            {% endif %}
            {% if page < pages %}
            <a class="button button-secondary"
               href="{{ url_for('assets',page=page+1,q=q,project_id=selected_project) }}">Next</a>
            {% endif %}
        </div>
    </div>
</section>
{% endblock %}
'''

Path("templates/assets.html").write_text(template)
print("Asset Library pagination patch applied.")
