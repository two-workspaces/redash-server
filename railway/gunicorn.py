# Railway wrapper: gunicorn settings on top of the ones upstream's entrypoint passes.
import os

# Redash is loaded once and the web workers share that memory.
preload_app = True
worker_tmp_dir = "/dev/shm"


def on_starting(server):
    os.environ.pop("ADMIN_PASSWORD", None)


def post_worker_init(worker):
    # Browsers don't send the sign-in cookies with requests started by other sites. Upstream's own
    # check (REDASH_ENFORCE_CSRF) covers the sign-in form, but in 26.9.0 it no longer recognizes a
    # signed-in session, whose key was renamed in flask-login.
    worker.wsgi.config.setdefault("REMEMBER_COOKIE_SAMESITE", "Lax")
    worker.wsgi.config["SESSION_COOKIE_SAMESITE"] = "Lax"


def pre_fork(server, worker):
    # Keeps Python's garbage collector from touching, and so copying, the shared memory.
    import gc

    gc.collect()
    gc.freeze()
