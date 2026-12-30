"""Serve the desktop UI and API on one private loopback origin."""
import asyncio
import os
import secrets
import socket
import sys
import threading
from pathlib import Path

import uvicorn
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response
from starlette.staticfiles import StaticFiles

from agentforge.app import create_app

DATA = Path(os.environ["AGENTFORGE_DATA_DIR"])
CSP = ("default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
       "frame-ancestors 'none'; form-action 'self'; base-uri 'none'; object-src 'none'")


def desktop(port, ui, nonce):
    host = f"127.0.0.1:{port}"
    origin = "http://" + host
    os.environ["AGENTFORGE_ALLOWED_ORIGINS"] = origin
    app = create_app()
    cookie = f"af_desktop_{port}"
    session = secrets.token_urlsafe(32)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        nonlocal nonce
        if request.headers.get("host") != host or request.headers.get("origin", origin) != origin:
            return Response(status_code=403)
        if nonce and request.url.path == "/launch/" + nonce:
            nonce = None
            response = RedirectResponse("/", status_code=303)
            response.set_cookie(cookie, session, httponly=True, samesite="strict")
        elif request.cookies.get(cookie) != session:
            return Response(status_code=401)
        else:
            if request.url.path.startswith("/launch/"):
                return Response(status_code=404)
            token = (DATA / "auth-token").read_bytes().strip()
            headers = [(k, v) for k, v in request.scope["headers"] if k != b"authorization"]
            request.scope["headers"] = headers + [(b"authorization", b"Bearer " + token)]
            response = await call_next(request)
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    app.mount("/", StaticFiles(directory=ui, html=True))
    return app


async def serve(ui):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        nonce = secrets.token_urlsafe(32)
        config = uvicorn.Config(desktop(port, ui, nonce), proxy_headers=False,
                                access_log=False, timeout_graceful_shutdown=4)
        server = uvicorn.Server(config)

        def watch_parent():
            try:
                os.read(0, 1)
            finally:
                server.should_exit = True

        threading.Thread(target=watch_parent, daemon=True).start()
        task = asyncio.create_task(server.serve(sockets=[sock]))
        while not server.started and not task.done():
            await asyncio.sleep(0.05)
        if server.started:
            print(f"READY {port} {nonce}", flush=True)
        await task


if __name__ == "__main__":
    asyncio.run(serve(sys.argv[1]))
