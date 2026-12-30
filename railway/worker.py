# Railway wrapper: Redash's scheduler and query workers in one container. Upstream runs each of
# them, and a health checker, as a Python process of its own that loads all of Redash. Here Redash
# is loaded once and the processes are forked from it, so they share that memory.
# The parent restarts a process that ends, and one that has stopped taking work (the same check as
# upstream's `rq healthcheck`).
import gc
import os
import signal
import socket
import sys
import time

from rq import Connection
from rq.worker import WorkerStatus
from rq.utils import utcnow
from sqlalchemy.orm import configure_mappers

from redash import create_app, rq_redis_connection
from redash.tasks import periodic_job_definitions, rq_scheduler, schedule_periodic_jobs
from redash.tasks.worker import Worker
from redash.worker import default_queues

WORKERS = int(sys.argv[1])
QUEUES = [q for q in os.environ.get("QUEUES", "").replace(",", " ").split() if q] or default_queues
children = {}  # pid -> (name, started)
stopping = False


def log(message):
    print(f"[railway] {message}", flush=True)


def run_scheduler():
    schedule_periodic_jobs(periodic_job_definitions())
    rq_scheduler.run()


def run_worker():
    with Connection(rq_redis_connection):
        Worker(QUEUES, log_job_description=False, job_monitoring_interval=5).work()


def start(name):
    pid = os.fork()
    if pid:
        children[pid] = (name, time.monotonic())
        return
    code = 1
    try:
        for s in (signal.SIGTERM, signal.SIGINT):
            signal.signal(s, signal.SIG_DFL)
        with app.app_context():
            run_scheduler() if name == "scheduler" else run_worker()
        code = 0
    except SystemExit as error:
        code = error.code if isinstance(error.code, int) else 0
    except BaseException:
        import traceback

        traceback.print_exc()
    finally:
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(code)


def stop(*_):
    global stopping
    stopping = True
    for pid in list(children):
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass


def reap(block=False):
    while children:
        try:
            pid, status = os.waitpid(-1, 0 if block else os.WNOHANG)
        except (ChildProcessError, InterruptedError):
            return
        if pid == 0:
            return
        name, started = children.pop(pid, (None, 0))
        if name and not stopping:
            log(f"{name} ended ({os.waitstatus_to_exitcode(status)}); starting it again")
            if time.monotonic() - started < 10:
                time.sleep(5)
            start(name)


def check_stuck():
    try:
        known = {w.pid: w for w in Worker.all(connection=rq_redis_connection) if w.hostname == socket.gethostname()}
        for pid, (name, started) in list(children.items()):
            if name == "scheduler" or time.monotonic() - started < 120:
                continue
            worker = known.get(pid)
            if worker:
                seen = (utcnow().replace(tzinfo=None) - worker.last_heartbeat.replace(tzinfo=None)).total_seconds()
                if worker.get_state() == WorkerStatus.BUSY or seen < 60 or not sum(len(q) for q in worker.queues):
                    continue
            log(f"{name} no longer takes work; restarting it")
            os.kill(pid, signal.SIGKILL)
    except Exception as error:  # noqa: BLE001 - Redis is away: the processes retry by themselves
        log(f"worker check skipped: {type(error).__name__}")


app = create_app()
configure_mappers()
rq_redis_connection.connection_pool.disconnect()
# Keeps Python's garbage collector from touching, and so copying, the memory the processes share.
gc.collect()
gc.freeze()
signal.signal(signal.SIGTERM, stop)
signal.signal(signal.SIGINT, stop)
start("scheduler")
for n in range(WORKERS):
    start(f"worker {n + 1}")
log(f"scheduler and {WORKERS} query worker(s) started")
last = time.monotonic()
while not stopping:
    time.sleep(1)
    reap()
    if time.monotonic() - last >= 60:
        last = time.monotonic()
        check_stuck()
reap(block=True)
log("stopped")
