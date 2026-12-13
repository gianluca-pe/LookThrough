"""One Waitress listener and one writer process per Mac preview directory."""
from contextlib import contextmanager
import fcntl
from http.client import HTTPConnection
import os
from threading import Event, Thread

from waitress import create_server, wasyncore


@contextmanager
def exclusive(folder):
    if folder.is_symlink():
        raise ValueError("The preview folder cannot be a symbolic link.")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(folder / ".running", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


@contextmanager
def serve(folder):
    from app import create_app
    from desktop.samples import prepare_samples

    prepare_samples(folder)
    application = create_app({
        "INSTANCE_PATH": str(folder), "WEB_TRIAL": True,
        "SESSION_COOKIE_SAMESITE": "Strict",
    })
    # Apply to chooser, datasets, static files and error responses alike.
    def guarded(environ, start_response):
        def headers(status, values, exc_info=None):
            values.append(("Content-Security-Policy",
                           "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                           "img-src 'self' data:; base-uri 'none'; object-src 'none'; "
                           "frame-ancestors 'none'; form-action 'self'"))
            return start_response(status, values, exc_info)
        return application(environ, headers)

    sockets = {}
    server = create_server(guarded, host="127.0.0.1", port=0, map=sockets)
    stop = Event()

    def listen():
        while not stop.is_set():
            wasyncore.loop(timeout=0.2, map=sockets, count=1)

    thread = Thread(target=listen, name="Local Waitress")
    thread.start()
    try:
        port = int(server.effective_port)
        probe = HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            probe.request("GET", "/health")
            response = probe.getresponse()
            if response.status != 200 or response.read() != b"ok\n":
                raise RuntimeError("Local health check failed.")
        finally:
            probe.close()
        yield f"http://127.0.0.1:{port}"
    finally:
        stop.set()
        server.pull_trigger()
        thread.join()
        wasyncore.close_all(map=sockets)
        server.task_dispatcher.shutdown()
