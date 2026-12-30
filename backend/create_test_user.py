from getpass import getpass

from app.db.session import SessionLocal
from app.models import User
from passlib.context import CryptContext

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

db = SessionLocal()

try:
    username = input("Enter username: ").strip()
    email = input("Enter email: ").strip()
    password = getpass("Enter password: ")

    if not username or not email or not password:
        raise ValueError("All fields are required.")

    test_user = User(
        username=username,
        email=email,
        hashed_password=pwd_context.hash(password)
    )

    db.add(test_user)
    db.commit()
    db.refresh(test_user)

    print("Test user created successfully!")
    print("User ID:", test_user.id)

except Exception:
    db.rollback()
    raise

finally:
    db.close()
