# Railway wrapper: creates or upgrades Redash's tables and, on the first boot, the organization and
# its administrator, all before the web port opens. A fresh Redash hands both to whoever opens
# /setup first. Every step can be cut off and run again.
# Exit code 0: ready. 10: a setting is wrong (title line, then the explanation, in argv[1]).
import os
import re
import sys

import sqlalchemy
from flask_migrate import upgrade

from redash import create_app, settings
from redash.cli.database import create_tables, load_extensions
from redash.models import DataSource, Group, Organization, User, db

NOTICE = sys.argv[1]
LOCK = 26090026


def refuse(title, text):
    with open(NOTICE, "w", encoding="utf-8") as f:
        f.write(f"{title}\n{text}\n")
    sys.exit(10)


def log(message):
    print(f"[railway] {message}", flush=True)


def admin_settings():
    name = os.environ.get("ADMIN_NAME", "").strip() or "Admin"
    email = os.environ.get("ADMIN_EMAIL", "").strip().lower()
    password = os.environ.get("ADMIN_PASSWORD", "")
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        refuse("ADMIN_EMAIL is not valid", "`ADMIN_EMAIL` must be an email address. It is the name you sign in with, and it doesn't have to receive mail.")
    if len(password) < 8:
        refuse("ADMIN_PASSWORD is too short", "`ADMIN_PASSWORD` must have at least 8 characters. The template generates one. It is only used to create the administrator on the first start.")
    return name, email, password


def prepare():
    tables = sqlalchemy.inspect(db.engine).get_table_names()
    fresh = "alembic_version" not in tables or not db.engine.execute("SELECT 1 FROM alembic_version").first()
    if fresh:
        if "organizations" in tables and db.engine.execute("SELECT 1 FROM organizations").first():
            refuse("Redash's database is not complete", "The database has Redash data but no schema version, so it can't be upgraded safely. Restore a backup of the Postgres volume, or point `REDASH_DATABASE_URL` at an empty database.")
        if tables:
            others = set(tables) - set(db.metadata.tables) - {"alembic_version"}
            if others:
                refuse("The database is not empty", "The database in `REDASH_DATABASE_URL` has tables of another application. Redash needs a database of its own.")
            # An install cut off halfway: nothing has been saved in it yet.
            log("the last install was cut off; creating the tables again")
            with db.engine.begin() as connection:
                connection.execute("DROP TABLE IF EXISTS alembic_version")
            sqlalchemy.orm.configure_mappers()
            db.drop_all()
        log("creating the tables")
        create_tables.callback.__wrapped__()
    else:
        load_extensions(db)
        upgrade()

    # A data source that can't be decrypted means REDASH_SECRET_KEY has changed. Say so, rather
    # than let every page with a data source fail.
    source = db.session.query(DataSource.id).order_by(DataSource.id).first()
    if source:
        try:
            db.session.query(DataSource.options).filter(DataSource.id == source.id).first()
        except Exception as error:  # noqa: BLE001 - cryptography's InvalidToken, wrapped or not
            if "InvalidToken" not in f"{type(error).__name__} {error!r}":
                raise
            refuse("REDASH_SECRET_KEY has changed", "The data sources saved in this Redash were encrypted with another `REDASH_SECRET_KEY`. Put the old value back and redeploy. Nothing was changed.")

    org = Organization.query.order_by(Organization.id).first()
    if org and User.query.filter(User.org == org).first():
        return
    name, email, password = admin_settings()
    # Same records as upstream's /setup, in one transaction.
    if not org:
        org = Organization(name=os.environ.get("REDASH_ORG_NAME", "").strip() or "Redash", slug="default", settings={})
        db.session.add_all([
            org,
            Group(name="admin", permissions=Group.ADMIN_PERMISSIONS, org=org, type=Group.BUILTIN_GROUP),
            Group(name="default", permissions=Group.DEFAULT_PERMISSIONS, org=org, type=Group.BUILTIN_GROUP),
        ])
        db.session.flush()
    groups = Group.query.filter(Group.org == org, Group.type == Group.BUILTIN_GROUP).all()
    user = User(org=org, name=name, email=email, group_ids=[g.id for g in sorted(groups, key=lambda g: g.id)])
    user.hash_password(password)
    db.session.add(user)
    db.session.commit()
    log(f"created the administrator {email}")


app = create_app()
with app.app_context():
    connection = db.engine.connect()
    connection.execute(sqlalchemy.text("SELECT pg_advisory_lock(:k)"), k=LOCK)
    prepare()
