"""Create a camp and staff accounts interactively on the selected database."""
from getpass import getpass
from .database import Base, engine, SessionLocal
from .models import Camp, User
from .security import hash_secret

def main():
    Base.metadata.create_all(bind=engine)
    name = input("Camp name: ").strip()
    location = input("Camp location label: ").strip()
    code = getpass("Camp access code: ")
    if not name or not location or len(code) < 8:
        raise SystemExit("Name, location and an access code of at least 8 characters are required.")
    accounts = []
    for role in ("coordinator", "team"):
        username = input(f"{role} username: ").strip()
        password = getpass(f"{role} password: ")
        if not username or len(password) < 12:
            raise SystemExit("Use a username and a password of at least 12 characters.")
        accounts.append((username, password, role))
    if accounts[0][0] == accounts[1][0]:
        raise SystemExit("Usernames must differ.")
    with SessionLocal() as db:
        if any(db.query(User).filter_by(username=u).first() for u, _, _ in accounts):
            raise SystemExit("A username already exists.")
        camp = Camp(name=name[:150], location=location[:200], access_code_hash=hash_secret(code))
        db.add(camp)
        db.flush()
        for username, password, role in accounts:
            db.add(User(username=username[:100], password_hash=hash_secret(password), role=role, camp_id=camp.id))
        db.commit()
    print("Camp and staff accounts created.")

if __name__ == "__main__":
    main()

