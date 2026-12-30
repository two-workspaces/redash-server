# Railway wrapper: checks that run before Redash is imported, so they are quick and their result
# can be shown on the notice page. Exit code 0: fine. 10: a setting is wrong. 1: no answer yet.
# On failure the output is a title line, then the explanation.
# Usage: python3 check.py vars | services
import os
import re
import sys
from urllib.parse import urlsplit

env = os.environ


def fail(title, text, code=10):
    print(title)
    print(text)
    sys.exit(code)


def check_vars():
    for name, scheme, service in (
        ("REDASH_DATABASE_URL", ("postgresql", "postgres"), "Postgres"),
        ("REDASH_REDIS_URL", ("redis", "rediss"), "Redis"),
    ):
        value = env.get(name, "")
        try:
            url = urlsplit(value)
            ok = url.scheme in scheme and url.hostname and (url.port or True)
        except ValueError:
            ok = False
        if not ok:
            fail(
                f"{name} is not valid",
                f"`{name}` must be the address of the {service} service. The template sets it to a reference to that service's variables; put the reference back and redeploy.",
            )
    for name, use in (
        ("REDASH_COOKIE_SECRET", "signs the sign-in sessions"),
        ("REDASH_SECRET_KEY", "encrypts the credentials of your data sources"),
    ):
        if len(env.get(name, "")) < 16:
            fail(
                f"{name} is missing or too short",
                f"`{name}` {use} and must have at least 16 characters. The template generates one. If this Redash has already been used, put back the value it had: with another one the saved data sources can't be read.",
            )
    host = env.get("REDASH_HOST", "")
    if host and not re.fullmatch(r"https?://[A-Za-z0-9.-]+(:\d+)?", host):
        fail(
            "REDASH_HOST is not valid",
            "`REDASH_HOST` must be the public address of this site without a path, like `https://redash.example.com`. The template sets it to the Railway domain, so check that the service has a public domain.",
        )
    for name in ("REDASH_WEB_WORKERS", "WORKERS_COUNT"):
        if env.get(name) and not re.fullmatch(r"[1-9]\d?", env[name]):
            fail(f"{name} is not valid", f"`{name}` must be a whole number from 1 to 99. Remove it to let the template choose from the memory of the service.")


def check_services():
    import psycopg2
    import redis

    url = env["REDASH_DATABASE_URL"]
    host = urlsplit(url).hostname
    try:
        psycopg2.connect(url, connect_timeout=5).close()
    except psycopg2.OperationalError as error:
        text = str(error)
        if re.search(r"password authentication failed|does not exist|no pg_hba", text):
            fail(
                "Postgres refused the connection",
                f"Postgres at `{host}` answered, but refused the user, password or database in `REDASH_DATABASE_URL`. If you changed a variable on the Postgres service, note that the database keeps the password it was created with; put the old one back and redeploy.",
            )
        fail(
            "Waiting for Postgres",
            f"Redash can't reach Postgres at `{host}`. It tries again every few seconds and starts by itself once the database answers. Check that the Postgres service is running.",
            1,
        )
    rurl = env["REDASH_REDIS_URL"]
    rhost = urlsplit(rurl).hostname
    try:
        redis.from_url(rurl, socket_connect_timeout=5, socket_timeout=5).ping()
    except redis.exceptions.AuthenticationError:
        fail(
            "Redis refused the connection",
            f"Redis at `{rhost}` answered, but refused the password in `REDASH_REDIS_URL`. The template sets it to a reference to the Redis service's password; put the reference back and redeploy.",
        )
    except redis.exceptions.RedisError as error:
        if "NOAUTH" in str(error) or "WRONGPASS" in str(error):
            fail("Redis refused the connection", f"Redis at `{rhost}` refused the password in `REDASH_REDIS_URL`.")
        fail(
            "Waiting for Redis",
            f"Redash can't reach Redis at `{rhost}`. It tries again every few seconds and starts by itself once Redis answers. Check that the Redis service is running.",
            1,
        )


{"vars": check_vars, "services": check_services}[sys.argv[1]]()
