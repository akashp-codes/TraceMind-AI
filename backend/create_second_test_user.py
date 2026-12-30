from getpass import getpass

from app.db.session import SessionLocal
from app.models.user import User
from app.services.auth_service import pwd_context

db = SessionLocal()

try:
    username = input("Enter username: ").strip()
    email = input("Enter email: ").strip()
    password = getpass("Enter password: ")

    if not username or not email or not password:
        raise ValueError("All fields are required.")

    existing_user = db.query(User).filter(
        User.email == email
    ).first()

    if existing_user:
        print("User already exists.")
        print("User ID:", existing_user.id)
    else:
        second_user = User(
            username=username,
            email=email,
            hashed_password=pwd_context.hash(password)
        )

        db.add(second_user)
        db.commit()
        db.refresh(second_user)

        print("User created successfully!")
        print("User ID:", second_user.id)
        print("Email:", second_user.email)

except Exception:
    db.rollback()
    raise

finally:
    db.close()
