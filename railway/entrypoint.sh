#!/bin/bash
# Railway wrapper for the official redash/redash image. One image, two services:
#   REDASH_ROLE=server  the web app and API. Prepares the database and creates the administrator
#                       before the port opens.
#   REDASH_ROLE=worker  the scheduler and the query workers. No port.
# Anything that would stop Redash at startup shows a notice page on $PORT instead (HTTP 200 on
# every path), so the deploy doesn't restart in a loop and the domain says what to fix.
set -u
cd /app
R=/opt/railway
export PYTHONPATH=/app
NOTICE=/tmp/railway-notice.txt
ROLE="${REDASH_ROLE:-server}"
export PORT="${PORT:-8080}"
notice_pid=""; job_pid=""

log() { echo "[railway] $*"; }
show_notice() { # title, body (paragraphs separated by blank lines)
  [ "$ROLE" = worker ] && return
  printf '%s\n%s\n' "$1" "$2" > "$NOTICE"
  if [ -z "$notice_pid" ] || ! kill -0 "$notice_pid" 2>/dev/null; then
    python3 "$R/notice.py" "$NOTICE" & notice_pid=$!
  fi
}
stop_notice() {
  if [ -n "$notice_pid" ]; then kill "$notice_pid" 2>/dev/null; wait "$notice_pid" 2>/dev/null; notice_pid=""; fi
}
on_term() {
  [ -n "$job_pid" ] && kill -TERM "$job_pid" 2>/dev/null
  stop_notice
  exit 0
}
trap on_term TERM INT
nap() { sleep "$1" & job_pid=$!; wait "$job_pid"; job_pid=""; }
hold() { # title, body: show the notice until the next deploy
  log "not started. $1: $(tr '\n' ' ' <<<"$2")"
  show_notice "$1" "$2"
  while :; do nap 3600; done
}
wait_for_services() {
  local tries=0 out rc last=""
  while :; do
    out=$(python3 "$R/check.py" services 2>&1); rc=$?
    [ $rc -eq 0 ] && return 0
    tries=$((tries + 1))
    if [ "$out" != "$last" ] || [ $((tries % 20)) -eq 0 ]; then
      log "$(head -n 1 <<<"$out"): $(tail -n 1 <<<"$out")"; last="$out"
    fi
    if [ $rc -eq 10 ] || [ $tries -ge 12 ]; then show_notice "$(head -n 1 <<<"$out")" "$(tail -n +2 <<<"$out")"; fi
    if [ $tries -lt 12 ]; then nap 5; else nap 15; fi
  done
}

lim=$(cat /sys/fs/cgroup/memory.max 2>/dev/null || echo max)
case "$lim" in ''|max|*[!0-9]*) mb=8192 ;; *) mb=$((lim / 1024 / 1024)) ;; esac
if [ "$mb" -lt 400 ]; then
  hold "Redash needs more memory" "This service has ${mb} MB of memory and needs at least 400 MB. Raise or remove its memory limit in Railway (Settings, Resources), then redeploy."
fi

out=$(python3 "$R/check.py" vars 2>&1) || hold "$(head -n 1 <<<"$out")" "$(tail -n +2 <<<"$out")"

# Railway's edge ends TLS and adds two addresses to X-Forwarded-For: the visitor's and its own.
export REDASH_PROXIES_COUNT="${REDASH_PROXIES_COUNT:-2}"
export REDASH_COOKIES_SECURE="${REDASH_COOKIES_SECURE:-true}"
export REDASH_ENFORCE_CSRF="${REDASH_ENFORCE_CSRF:-true}"
# Connections to Postgres are checked before use, so a database restart doesn't fail requests.
export SQLALCHEMY_ENABLE_POOL_PRE_PING="${SQLALCHEMY_ENABLE_POOL_PRE_PING:-true}"
# Freed memory goes back to the system sooner.
export MALLOC_ARENA_MAX="${MALLOC_ARENA_MAX:-2}"

case "$ROLE" in
server)
  wait_for_services
  for try in 1 2 3; do
    rm -f /tmp/railway-refused.txt
    python3 "$R/prepare.py" /tmp/railway-refused.txt & job_pid=$!
    wait "$job_pid"; rc=$?; job_pid=""
    [ $rc -eq 0 ] && break
    [ $rc -eq 10 ] && hold "$(head -n 1 /tmp/railway-refused.txt)" "$(tail -n +2 /tmp/railway-refused.txt)"
    [ $try -eq 3 ] && hold "Redash's database could not be prepared" "Creating or upgrading the tables failed three times (code $rc). The deploy logs have the full message. Your data was not deleted; redeploy to try again."
    log "preparing the database failed (code $rc); trying again in 10 seconds"
    nap 10
    wait_for_services
  done
  stop_notice
  unset ADMIN_PASSWORD
  if [ -z "${REDASH_WEB_WORKERS:-}" ]; then
    REDASH_WEB_WORKERS=$((mb / 400)); [ "$REDASH_WEB_WORKERS" -lt 2 ] && REDASH_WEB_WORKERS=2; [ "$REDASH_WEB_WORKERS" -gt 4 ] && REDASH_WEB_WORKERS=4
  fi
  export REDASH_WEB_WORKERS REDASH_GUNICORN_BIND="[::]:$PORT"
  export GUNICORN_CMD_ARGS="--config $R/gunicorn.py ${GUNICORN_CMD_ARGS:-}"
  log "starting Redash with $REDASH_WEB_WORKERS web workers on port $PORT"
  exec /app/bin/docker-entrypoint server
  ;;
worker)
  wait_for_services
  # The server creates and upgrades the tables; wait for it.
  tries=0
  until python3 "$R/schema.py"; do
    [ $((tries % 12)) -eq 0 ] && log "waiting for the Redash service to prepare the database"
    tries=$((tries + 1)); nap 5
  done
  if [ -z "${WORKERS_COUNT:-}" ]; then
    WORKERS_COUNT=$((mb / 450)); [ "$WORKERS_COUNT" -lt 1 ] && WORKERS_COUNT=1; [ "$WORKERS_COUNT" -gt 4 ] && WORKERS_COUNT=4
  fi
  exec python3 "$R/worker.py" "$WORKERS_COUNT"
  ;;
*)
  hold "REDASH_ROLE is not valid" "\`REDASH_ROLE\` is \`server\` on the Redash service and \`worker\` on the Worker service. Leave it as the template set it."
  ;;
esac
