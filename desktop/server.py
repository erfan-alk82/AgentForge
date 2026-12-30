"""Serve the desktop UI and API on one private loopback origin."""
import asyncio
import json
import os
import secrets
import socket
import sqlite3
from contextlib import closing
import sys
import threading
from pathlib import Path

import uvicorn
import httpx
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response
from starlette.staticfiles import StaticFiles

from agentforge.app import create_app

DATA = Path(os.environ["AGENTFORGE_DATA_DIR"])
CSP = ("default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
       "frame-ancestors 'none'; form-action 'self'; base-uri 'none'; object-src 'none'")


def desktop(port, ui, nonce, disconnected):
    host = f"127.0.0.1:{port}"
    origin = "http://" + host
    os.environ["AGENTFORGE_ALLOWED_ORIGINS"] = origin
    app = create_app()
    cookie = f"af_desktop_{port}"
    session = secrets.token_urlsafe(32)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        nonlocal nonce
        if disconnected.is_set():
            return Response(status_code=503, headers={"Connection": "close"})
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
            if response.headers.get("content-type", "").startswith("text/event-stream"):
                response.body_iterator = until_exit(response.body_iterator, disconnected)
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    app.mount("/", StaticFiles(directory=ui, html=True))
    return app, {cookie: session}


async def until_exit(body, disconnected):
    """Finish long-lived event streams before uvicorn starts draining requests."""
    stop = asyncio.create_task(disconnected.wait())
    chunk = None
    try:
        while not stop.done():
            chunk = asyncio.create_task(anext(body))
            await asyncio.wait((stop, chunk), return_when=asyncio.FIRST_COMPLETED)
            if stop.done():
                break
            try:
                yield chunk.result()
            except StopAsyncIteration:
                break
    finally:
        tasks = [stop] if chunk is None else [stop, chunk]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def monitor(port, cookies):
    seen = set()
    async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}/api/v1/",
                                 cookies=cookies, trust_env=False) as client:
        while True:
            try:
                summary = (await client.get("monitoring/summary")).raise_for_status().json()
                pending = set()
                if summary["pending_approvals"]:
                    inbox = (await client.get("approvals/inbox")).raise_for_status().json()
                    pending = {item["id"] for item in inbox}
                status = [summary["active_runs"], len(pending), bool(pending - seen)]
                seen = pending
                print("STATUS", json.dumps(status), flush=True)
            except (httpx.HTTPError, KeyError, ValueError):
                print("STATUS null", flush=True)
            await asyncio.sleep(5)


async def serve(ui):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        nonce = secrets.token_urlsafe(32)
        disconnected = asyncio.Event()
        app, cookies = desktop(port, ui, nonce, disconnected)
        config = uvicorn.Config(app, proxy_headers=False,
                                access_log=False, timeout_graceful_shutdown=4)
        server = uvicorn.Server(config)
        loop = asyncio.get_running_loop()

        def watch_parent():
            try:
                os.read(0, 1)
            finally:
                loop.call_soon_threadsafe(disconnected.set)

        threading.Thread(target=watch_parent, daemon=True).start()
        task = asyncio.create_task(server.serve(sockets=[sock]))
        while not server.started and not task.done():
            await asyncio.sleep(0.05)
        if server.started:
            print(f"READY {port} {nonce}", flush=True)
            watcher = asyncio.create_task(monitor(port, cookies))
            closing = asyncio.create_task(disconnected.wait())
            try:
                await asyncio.wait((task, closing), return_when=asyncio.FIRST_COMPLETED)
            finally:
                watcher.cancel()
                closing.cancel()
                await asyncio.gather(watcher, closing, return_exceptions=True)
            if not task.done():
                # Let the WebView drain requests already queued on keep-alive sockets.
                await asyncio.sleep(0.35)
                server.should_exit = True
            await task
        else:
            await task


def backup(target):
    source = (DATA / "agentforge.db").as_uri() + "?mode=ro"
    with target.open("xb"):
        pass
    try:
        with closing(sqlite3.connect(source, uri=True)) as db:
            with closing(sqlite3.connect(target)) as output:
                db.backup(output)
    except Exception:
        target.unlink(missing_ok=True)
        raise


if __name__ == "__main__" and sys.argv[1] == "--backup":
    backup(Path(sys.argv[2]))
elif __name__ == "__main__":
    asyncio.run(serve(sys.argv[1]))
