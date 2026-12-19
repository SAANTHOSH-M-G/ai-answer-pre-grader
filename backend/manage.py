"""Command-line account tools, for when nobody can sign in.

    python backend/manage.py create-admin
    python backend/manage.py reset-password <username>
    python backend/manage.py list-users
    python backend/manage.py backup
"""

import getpass
import os
import shutil
import sqlite3
import sys
from datetime import datetime

import config

import auth
import db


def ask_password():
    while True:
        first = getpass.getpass("New password: ")
        if first != getpass.getpass("Repeat password: "):
            print("Passwords don't match, try again.")
            continue
        try:
            return auth.validate_password(first)
        except auth.AuthError as exc:
            print(exc)


def main(argv):
    db.init_db()
    if len(argv) < 2:
        print(__doc__)
        return 1
    command = argv[1]

    if command == "create-admin":
        username = input("Username: ").strip()
        name = input("Full name: ").strip()
        try:
            auth.create_user(username, name, ask_password(), role="admin")
        except auth.AuthError as exc:
            print(exc)
            return 1
        print(f"Administrator '{username}' created.")
        return 0

    if command == "reset-password" and len(argv) == 3:
        row = db.query_one("SELECT id FROM users WHERE username = ?", (argv[2],))
        if row is None:
            print("No such user.")
            return 1
        auth.set_password(row["id"], ask_password())
        db.execute("UPDATE users SET active = 1 WHERE id = ?", (row["id"],))
        db.audit(None, "password_reset_cli", argv[2])
        print("Password changed and account re-activated.")
        return 0

    if command == "backup":
        stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
        target = os.path.join(config.PROJECT_ROOT, "backups", stamp)
        os.makedirs(target, exist_ok=True)
        # SQLite's backup API copies a consistent snapshot even while the
        # server is running.
        source = sqlite3.connect(config.DB_PATH)
        dest = sqlite3.connect(os.path.join(target, "pregrader.db"))
        with dest:
            source.backup(dest)
        source.close()
        dest.close()
        if os.path.isdir(config.SCANS_DIR):
            shutil.copytree(config.SCANS_DIR, os.path.join(target, "scans"))
        print(f"Backup saved to {target}")
        return 0

    if command == "list-users":
        for row in db.query("SELECT username, display_name, role, active FROM users ORDER BY username"):
            state = "active" if row["active"] else "disabled"
            print(f"{row['username']:<20} {row['role']:<8} {state:<9} {row['display_name']}")
        return 0

    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
