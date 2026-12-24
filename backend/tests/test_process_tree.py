"""A command and everything it started are stopped together (ADR 0039).

Each started process holds a socket to the test and blocks on it, so "stopped" is seen as
the end of that connection: no pid lookups and no fixed waits.
"""

import asyncio
import shlex
import socket
import sys
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

from agentforge.agent import process_tree
from agentforge.agent.process_tree import ProcessTree
from agentforge.agent.workspace import Workspace

WAIT_S = 30.0
# Long enough for two Python processes to start on a slow CI machine.
TIMEOUT_S = 8.0

# Says it is up, then lives until the test closes the connection.
CHILD = """
import socket, sys
link = socket.create_connection(("127.0.0.1", int(sys.argv[1])))
link.sendall(b"x")
link.settimeout(60)
link.recv(1)
"""

# Starts the child, then waits for it, or leaves it behind with or without its output pipes.
PARENT = """
import subprocess, sys
options = {}
if sys.argv[2] == "detach-output":
    null = subprocess.DEVNULL
    options = {"stdin": null, "stdout": null, "stderr": null}
child = subprocess.Popen([sys.executable, "child.py", sys.argv[1]], **options)
if sys.argv[2] == "wait":
    child.wait()
else:
    print("parent done", flush=True)
"""


@pytest.fixture
def server() -> Iterator[socket.socket]:
    with socket.create_server(("127.0.0.1", 0)) as listener:
        listener.settimeout(WAIT_S)
        yield listener


@pytest.fixture
def scripts(tmp_path: Path) -> Path:
    (tmp_path / "child.py").write_text(CHILD)
    (tmp_path / "parent.py").write_text(PARENT)
    return tmp_path


def _argv(server: socket.socket, mode: str) -> list[str]:
    return [sys.executable, "parent.py", str(server.getsockname()[1]), mode]


def _started(server: socket.socket) -> socket.socket:
    link, _ = server.accept()
    link.settimeout(WAIT_S)
    assert link.recv(1) == b"x"
    return link


def _assert_stopped(link: socket.socket) -> None:
    with link:
        try:
            assert link.recv(1) == b""
        except ConnectionError:
            pass  # Windows resets the connection of a killed process.


@pytest.mark.parametrize("mode", ["wait", "leave"])
def test_a_timeout_stops_what_the_command_started(
    server: socket.socket, scripts: Path, mode: str
) -> None:
    # "leave": the command itself has exited, but its child still holds the output pipe.
    results: list[tuple[int | None, bytes, bytes]] = []
    argv = _argv(server, mode)
    runner = threading.Thread(
        target=lambda: results.append(ProcessTree().run(argv, scripts, TIMEOUT_S))
    )
    runner.start()
    # Read while the child is alive: Windows drops unread data when a process is killed.
    link = _started(server)

    _assert_stopped(link)
    runner.join(WAIT_S)
    [(code, output, _)] = results
    assert code is None
    assert (b"parent done" in output) == (mode == "leave")


def test_kill_before_the_command_starts_still_stops_it(scripts: Path) -> None:
    (scripts / "forever.py").write_text("import time\ntime.sleep(60)\n")
    tree = ProcessTree()
    tree.kill()

    code, _, _ = tree.run([sys.executable, "forever.py"], scripts, WAIT_S)

    assert code != 0


def test_kill_from_another_thread(server: socket.socket, scripts: Path) -> None:
    tree = ProcessTree()
    runner = threading.Thread(target=tree.run, args=(_argv(server, "wait"), scripts, 60))
    runner.start()
    link = _started(server)

    tree.kill()

    _assert_stopped(link)
    runner.join(WAIT_S)
    assert not runner.is_alive()


def test_a_finished_command_may_leave_a_process_running(
    server: socket.socket, scripts: Path
) -> None:
    code, _, _ = ProcessTree().run(_argv(server, "detach-output"), scripts, WAIT_S)

    assert code == 0
    with _started(server) as link:
        link.settimeout(1.0)
        with pytest.raises(TimeoutError):  # proving that nothing closed it
            link.recv(1)


@pytest.mark.anyio
async def test_cancelling_a_run_stops_its_command(server: socket.socket, scripts: Path) -> None:
    words = _argv(server, "wait")
    if sys.platform == "win32":
        command = "& " + " ".join("'" + word.replace("'", "''") + "'" for word in words)
    else:
        command = shlex.join(words)
    workspace = Workspace(scripts, max_output_chars=1000, command_timeout_s=60)
    task = asyncio.create_task(workspace.run_command(command))
    link = await asyncio.to_thread(_started, server)

    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task
    await asyncio.to_thread(_assert_stopped, link)


def test_the_method_is_the_one_for_this_system() -> None:
    expected = process_tree.JOB_OBJECT if sys.platform == "win32" else process_tree.PROCESS_GROUP
    assert process_tree.method() == expected
