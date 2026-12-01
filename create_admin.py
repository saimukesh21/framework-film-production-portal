from getpass import getpass
from app import app
from extensions import db
from models import User

def main():
    with app.app_context():
        existing = User.query.filter_by(role="Admin").first()
        if existing:
            print("An Admin account already exists. No account was created or changed.")
            return
        name=input("Admin name: ").strip()
        email=input("Admin email: ").strip().lower()
        if not name or not email:
            print("Name and email are required."); return
        if User.query.filter_by(email=email).first():
            print("That email already belongs to an account."); return
        password=getpass("Password (minimum 12 characters): ")
        confirm=getpass("Confirm password: ")
        if len(password)<12 or password!=confirm:
            print("Password must be at least 12 characters and both entries must match."); return
        user=User(name=name,email=email,role="Admin"); user.set_password(password)
        db.session.add(user); db.session.commit()
        print("Admin account created.")
if __name__=="__main__":
    main()
