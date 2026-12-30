# Railway wrapper: exit code 0 once the database has the schema version this image ships, so the
# worker never runs against tables the server is still creating or upgrading.
import glob
import os
import re
import sys

import psycopg2

versions, parents = set(), set()
for path in glob.glob("/app/migrations/versions/*.py"):
    text = open(path, encoding="utf-8").read()
    versions.update(re.findall(r"^revision\s*=\s*['\"](\w+)['\"]", text, re.M))
    for line in re.findall(r"^down_revision\s*=\s*(.+)$", text, re.M):
        parents.update(re.findall(r"['\"](\w+)['\"]", line))
heads = versions - parents
try:
    with psycopg2.connect(os.environ["REDASH_DATABASE_URL"], connect_timeout=5) as connection:
        cursor = connection.cursor()
        cursor.execute("SELECT version_num FROM alembic_version")
        done = {row[0] for row in cursor.fetchall()}
except psycopg2.Error:
    sys.exit(1)
sys.exit(0 if heads and heads <= done else 1)
