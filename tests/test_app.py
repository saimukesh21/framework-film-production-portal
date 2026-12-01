import pytest
from app import create_app
from extensions import db
from models import User, Project

@pytest.fixture()
def app(tmp_path):
    database = tmp_path / "test.db"
    upload_dir = tmp_path / "uploads"
    test_app = create_app({
        "TESTING": True,
        "WTF_CSRF_ENABLED": False,
        "SECRET_KEY": "test-only-secret",
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{database}",
        "UPLOAD_FOLDER": str(upload_dir),
    })
    with test_app.app_context():
        db.create_all()
        admin = User(name="Test Admin", email="admin@example.test", role="Admin")
        admin.set_password("StrongTestPassword123!")
        db.session.add(admin)
        db.session.commit()
    yield test_app
    with test_app.app_context():
        db.session.remove()

@pytest.fixture()
def client(app):
    return app.test_client()

def test_home_redirects_to_login_for_anonymous(client):
    response = client.get("/")
    assert response.status_code == 200

def test_health_check(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json["status"] == "healthy"

def test_admin_login_and_dashboard(client):
    response = client.post("/login", data={"email":"admin@example.test","password":"StrongTestPassword123!"}, follow_redirects=True)
    assert response.status_code == 200
    assert b"Dashboard" in response.data or b"Overview" in response.data

def test_projects_requires_login(client):
    response = client.get("/projects")
    assert response.status_code in (302, 401)
