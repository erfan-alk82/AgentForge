"""AgentForge CLI — terminal interface for the AgentForge API.

Uses Typer for:
- Rich, type-safe CLI with automatic help
- Built-in async support for API calls
- Easy subcommand organization
- Shell completion generation
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Annotated, Optional

import httpx
import typer
from rich.console import Console
from rich.json import JSON
from rich.live import Live
from rich.panel import Panel
from rich.prompt import Prompt
from rich.syntax import Syntax
from rich.table import Table

from agentforge.config import Settings

app = typer.Typer(
    name="agentforge",
    help="AgentForge — local-first multi-agent AI platform",
    add_completion=False,
    no_args_is_help=True,
    rich_markup_mode="rich",
)

console = Console()

# Global state for the CLI
class CLIState:
    base_url: str = "http://127.0.0.1:8000"
    api_key: Optional[str] = None
    json_output: bool = False
    client: Optional[httpx.AsyncClient] = None

state = CLIState()


def get_client() -> httpx.AsyncClient:
    """Get or create the async HTTP client."""
    if state.client is None:
        headers = {"Accept": "application/json"}
        if state.api_key:
            headers["Authorization"] = f"Bearer {state.api_key}"
        state.client = httpx.AsyncClient(
            base_url=state.base_url,
            headers=headers,
            timeout=httpx.Timeout(120.0, connect=10.0),
        )
    return state.client


async def close_client() -> None:
    """Close the HTTP client if open."""
    if state.client:
        await state.client.aclose()
        state.client = None


def print_json(data: dict | list) -> None:
    """Print data as JSON or formatted output."""
    if state.json_output:
        console.print(JSON.from_data(data))
    else:
        # Default: pretty print with rich
        console.print(Syntax(json.dumps(data, indent=2, default=str), "json"))


def print_table(rows: list[dict], columns: list[str], title: Optional[str] = None) -> None:
    """Print a table with the given columns."""
    if state.json_output:
        print_json(rows)
        return

    table = Table(title=title, show_header=True, header_style="bold cyan")
    for col in columns:
        table.add_column(col)
    for row in rows:
        table.add_row(*[str(row.get(col, "")) for col in columns])
    console.print(table)


def handle_error(e: Exception, context: str = "") -> None:
    """Handle and print errors consistently."""
    if state.json_output:
        print_json({"error": str(e), "context": context})
    else:
        console.print(f"[red]Error{' in ' + context if context else ''}:[/red] {e}")
    sys.exit(1)


# --- Callback for global options ----------------------------------------


def version_callback(value: bool) -> None:
    if value:
        from agentforge import __version__
        console.print(f"agentforge {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    ctx: typer.Context,
    url: Annotated[
        str,
        typer.Option(
            "--url",
            "-u",
            envvar="AGENTFORGE_URL",
            help="API server URL",
            show_default="http://127.0.0.1:8000",
        ),
    ] = "http://127.0.0.1:8000",
    api_key: Annotated[
        Optional[str],
        typer.Option(
            "--api-key",
            "-k",
            envvar="AGENTFORGE_API_KEY",
            help="API key for authentication",
        ),
    ] = None,
    json_output: Annotated[
        bool,
        typer.Option(
            "--json",
            "-j",
            help="Output as JSON for scripting",
        ),
    ] = False,
    version: Annotated[
        Optional[bool],
        typer.Option(
            "--version",
            "-v",
            callback=version_callback,
            is_eager=True,
            help="Show version and exit",
        ),
    ] = None,
) -> None:
    """AgentForge CLI — talk to the API from your terminal."""
    state.base_url = url.rstrip("/")
    state.api_key = api_key
    state.json_output = json_output


# --- API request helpers ------------------------------------------------


async def api_get(path: str, params: Optional[dict] = None) -> dict | list:
    client = get_client()
    resp = await client.get(path, params=params)
    resp.raise_for_status()
    return resp.json()


async def api_post(path: str, json_data: dict) -> dict:
    client = get_client()
    resp = await client.post(path, json=json_data)
    resp.raise_for_status()
    return resp.json()


async def api_put(path: str, json_data: dict) -> dict:
    client = get_client()
    resp = await client.put(path, json=json_data)
    resp.raise_for_status()
    return resp.json()


async def api_patch(path: str, json_data: dict) -> dict:
    client = get_client()
    resp = await client.patch(path, json=json_data)
    resp.raise_for_status()
    return resp.json()


async def api_delete(path: str) -> None:
    client = get_client()
    resp = await client.delete(path)
    resp.raise_for_status()


# --- Serve command -------------------------------------------------------


serve_app = typer.Typer(help="Start the API server")
app.add_typer(serve_app, name="serve")


@serve_app.callback(invoke_without_command=True)
def serve(
    ctx: typer.Context,
    host: Annotated[
        str,
        typer.Option("--host", help="Host to bind to"),
    ] = "127.0.0.1",
    port: Annotated[
        int,
        typer.Option("--port", "-p", help="Port to bind to"),
    ] = 8000,
    reload: Annotated[
        bool,
        typer.Option("--reload", help="Enable auto-reload for development"),
    ] = False,
) -> None:
    """Start the AgentForge API server (same as `python -m agentforge`)."""
    if ctx.invoked_subcommand is not None:
        return

    import uvicorn
    from agentforge.config import Settings

    settings = Settings.from_env()
    console.print(f"[green]Starting AgentForge API on {host}:{port}[/green]")
    uvicorn.run(
        "agentforge.app:create_app",
        factory=True,
        host=host,
        port=port,
        reload=reload,
    )


# --- Doctor command ------------------------------------------------------


doctor_app = typer.Typer(help="Check configuration and connectivity")
app.add_typer(doctor_app, name="doctor")


@doctor_app.command("check")
def doctor_check() -> None:
    """Run all health checks (config, database, providers, workspace)."""
    console.print(Panel.fit("[bold]AgentForge Doctor[/bold]", border_style="cyan"))

    settings = Settings.from_env()
    checks = []

    # Config check
    checks.append(("Config", "OK", f"data_dir={settings.data_dir}"))
    console.print(f"  [green]✓[/green] Config: data_dir={settings.data_dir}")

    # Database check
    try:
        from agentforge.storage import Storage
        storage = Storage(settings.db_path)
        storage.close()
        checks.append(("Database", "OK", str(settings.db_path)))
        console.print(f"  [green]✓[/green] Database: {settings.db_path}")
    except Exception as e:
        checks.append(("Database", "FAIL", str(e)))
        console.print(f"  [red]✗[/red] Database: {e}")

    # Workspace check
    try:
        ws_root = settings.default_workspace
        ws_root.mkdir(parents=True, exist_ok=True)
        test_file = ws_root / ".agentforge_write_test"
        test_file.write_text("ok")
        test_file.unlink()
        checks.append(("Workspace", "OK", str(ws_root)))
        console.print(f"  [green]✓[/green] Workspace: {ws_root} (writable)")
    except Exception as e:
        checks.append(("Workspace", "FAIL", str(e)))
        console.print(f"  [red]✗[/red] Workspace: {e}")

    # Providers check (async, run separately)
    async def check_providers():
        try:
            providers = await api_get("/api/v1/providers")
            if not providers:
                console.print("  [yellow]⚠[/yellow] Providers: none configured")
            else:
                for p in providers:
                    # Test each provider
                    test = await api_post(f"/api/v1/providers/{p['id']}/test", {})
                    status = "[green]✓[/green]" if test.get("ok") else "[red]✗[/red]"
                    console.print(f"  {status} Provider: {p['name']} ({p['model']}) - {test.get('message', '')}")
                    checks.append((f"Provider: {p['name']}", "OK" if test.get("ok") else "FAIL", test.get("message", "")))
        except httpx.ConnectError:
            console.print("  [yellow]⚠[/yellow] Providers: server not running (start with `agentforge serve`)")
        except Exception as e:
            console.print(f"  [red]✗[/red] Providers: {e}")

    asyncio.run(check_providers())

    # Summary
    failures = [c for c in checks if c[1] == "FAIL"]
    if failures:
        console.print(f"\n[red]Failed checks: {len(failures)}[/red]")
        sys.exit(1)
    else:
        console.print("\n[green]All checks passed![/green]")


# --- Run command ---------------------------------------------------------


run_app = typer.Typer(help="Start and manage agent runs")
app.add_typer(run_app, name="run")


@run_app.command()
def run_task(
    task: Annotated[str, typer.Argument(help="Task description")],
    team: Annotated[bool, typer.Option("--team", help="Run with a team (planner + executor)")] = False,
    workflow: Annotated[
        Optional[str], typer.Option("--workflow", "-w", help="Workflow name or ID")
    ] = None,
    workspace: Annotated[
        Optional[str], typer.Option("--workspace", help="Workspace path or name")
    ] = None,
    file: Annotated[
        list[str], typer.Option("--file", "-f", help="File to include in context")
    ] = [],
    provider: Annotated[
        Optional[str], typer.Option("--provider", help="Provider ID to use")
    ] = None,
    skills: Annotated[
        list[str], typer.Option("--skill", "-s", help="Skill IDs to attach")
    ] = [],
    json_output: Annotated[
        bool, typer.Option("--json", "-j", help="Output events as JSON lines")
    ] = False,
) -> None:
    """Start a task and stream its timeline with interactive approvals."""
    asyncio.run(_run_task_async(task, team, workflow, workspace, file, provider, skills, json_output))


async def _run_task_async(
    task: str,
    team: bool,
    workflow: Optional[str],
    workspace: Optional[str],
    files: list[str],
    provider: Optional[str],
    skills: list[str],
    json_output: bool,
) -> None:
    # Build request body
    body: dict = {"task": task}
    if team:
        body["mode"] = "team"
    if workflow:
        body["workflow_id"] = workflow
    if workspace:
        body["workspace_id"] = workspace
    if provider:
        body["provider_id"] = provider
    if skills:
        body["skills"] = skills

    # Handle file uploads
    uploads = []
    for f in files:
        path = Path(f)
        if path.exists():
            content = path.read_bytes()
            import base64
            uploads.append({"name": path.name, "content_base64": base64.b64encode(content).decode()})
        else:
            console.print(f"[yellow]Warning: file not found: {f}[/yellow]")
    if uploads:
        body["uploads"] = uploads

    try:
        # Create the run
        run = await api_post("/api/v1/runs", body)
        run_id = run["id"]
        console.print(f"[green]Started run[/green] {run_id[:8]}... - {task}")

        # Stream events
        await stream_run_events(run_id, json_output)

    except httpx.HTTPStatusError as e:
        handle_error(e, f"creating run: {e.response.text}")
    except Exception as e:
        handle_error(e, "starting run")


async def stream_run_events(run_id: str, json_output: bool) -> None:
    """Stream run events via SSE and handle approvals interactively."""
    client = get_client()
    after_seq = 0
    pending_approval: Optional[dict] = None

    async with client.stream(
        "GET", f"/api/v1/runs/{run_id}/events", params={"after": after_seq}
    ) as response:
        response.raise_for_status()

        async for line in response.aiter_lines():
            if not line or not line.startswith("data: "):
                continue

            import json as json_lib
            try:
                data = json_lib.loads(line[6:])
            except json_lib.JSONDecodeError:
                continue

            event_type = data.get("type", "")
            event_data = data.get("data", {})

            if json_output:
                console.print(json_lib.dumps({"type": event_type, "data": event_data}))
                continue

            # Handle different event types
            if event_type == "approval_requested":
                pending_approval = event_data
                await handle_approval_interactive(pending_approval, run_id)
            elif event_type == "approval_resolved":
                if pending_approval and pending_approval.get("id") == event_data.get("approval_id"):
                    pending_approval = None
                console.print(f"[green]Approval {event_data.get('decision')}[/green]")
            elif event_type == "run_completed":
                console.print(f"\n[bold green]Run completed[/bold green]: {event_data.get('result', '')[:200]}")
                break
            elif event_type == "run_failed":
                console.print(f"\n[bold red]Run failed[/bold red]: {event_data.get('error', '')}")
                break
            elif event_type == "run_cancelled":
                console.print("\n[yellow]Run cancelled[/yellow]")
                break
            elif event_type == "step":
                step_type = event_data.get("step_type", "")
                content = event_data.get("content", "")
                if step_type == "tool_call":
                    tool = event_data.get("tool", "")
                    console.print(f"  [cyan]Tool:[/cyan] {tool}")
                elif step_type == "llm":
                    console.print(f"  [dim]{content[:200]}[/dim]")
                else:
                    console.print(f"  [{step_type}] {content[:200]}")


async def handle_approval_interactive(approval: dict, run_id: str) -> None:
    """Handle an approval request interactively."""
    tool = approval.get("tool", "")
    arguments = approval.get("arguments", {})
    approval_id = approval.get("id", "")

    console.print(
        Panel(
            f"[bold]Tool:[/bold] {tool}\n"
            f"[bold]Arguments:[/bold] {json.dumps(arguments, indent=2)}",
            title=f"[yellow]Approval Required[/yellow] ({approval_id[:8]}...)",
            border_style="yellow",
        )
    )

    while True:
        choice = Prompt.ask(
            "Approve?",
            choices=["y", "n", "note"],
            default="y",
            show_choices=True,
        )

        if choice == "y":
            await api_post(f"/api/v1/approvals/{approval_id}", {"decision": "approve", "reason": ""})
            console.print("[green]Approved[/green]")
            break
        elif choice == "n":
            reason = Prompt.ask("Reason for rejection")
            await api_post(f"/api/v1/approvals/{approval_id}", {"decision": "reject", "reason": reason})
            console.print("[red]Rejected[/red]")
            break
        elif choice == "note":
            note = Prompt.ask("Note for the agent")
            await api_post(f"/api/v1/approvals/{approval_id}", {"decision": "note", "reason": note})
            console.print("[blue]Note sent[/blue]")
            break


@run_app.command("list")
def run_list(
    limit: Annotated[int, typer.Option("--limit", "-l", help="Maximum runs to show")] = 20,
) -> None:
    """List recent runs."""
    asyncio.run(_run_list_async(limit))


async def _run_list_async(limit: int) -> None:
    try:
        runs = await api_get("/api/v1/runs", params={"limit": limit})
        if state.json_output:
            print_json(runs)
        else:
            rows = []
            for r in runs:
                rows.append({
                    "ID": r["id"][:8] + "...",
                    "Status": r["status"],
                    "Mode": r.get("mode", "single"),
                    "Task": r["task"][:60] + ("..." if len(r["task"]) > 60 else ""),
                    "Created": r["created_at"][:19].replace("T", " "),
                })
            print_table(rows, ["ID", "Status", "Mode", "Task", "Created"], "Recent Runs")
    except Exception as e:
        handle_error(e, "listing runs")


@run_app.command("show")
def run_show(
    run_id: Annotated[str, typer.Argument(help="Run ID")],
) -> None:
    """Show run details and events."""
    asyncio.run(_run_show_async(run_id))


async def _run_show_async(run_id: str) -> None:
    try:
        run = await api_get(f"/api/v1/runs/{run_id}")
        events = await api_get(f"/api/v1/runs/{run_id}/events.json")

        if state.json_output:
            print_json({"run": run, "events": events})
        else:
            console.print(Panel(f"[bold]Run {run_id}[/bold]", border_style="cyan"))
            console.print(f"Task: {run['task']}")
            console.print(f"Status: {run['status']}")
            console.print(f"Mode: {run.get('mode', 'single')}")
            console.print(f"Provider: {run['provider_id']}")
            console.print(f"Workspace: {run['workspace']}")
            console.print(f"Created: {run['created_at']}")
            if run.get("result"):
                console.print(f"\nResult:\n{run['result']}")
            if run.get("error"):
                console.print(f"\nError:\n{run['error']}")

            if events:
                console.print(f"\n[bold]Events ({len(events)})[/bold]")
                for e in events:
                    console.print(f"  {e['seq']:3d} {e['type']}: {str(e['data'])[:100]}")
    except Exception as e:
        handle_error(e, f"showing run {run_id}")


@run_app.command("cancel")
def run_cancel(
    run_id: Annotated[str, typer.Argument(help="Run ID")],
) -> None:
    """Cancel a running run."""
    asyncio.run(_run_cancel_async(run_id))


async def _run_cancel_async(run_id: str) -> None:
    try:
        run = await api_post(f"/api/v1/runs/{run_id}/cancel", {})
        console.print(f"[green]Run cancelled[/green]: {run['id'][:8]}...")
    except Exception as e:
        handle_error(e, f"cancelling run {run_id}")


@run_app.command("continue")
def run_continue(
    run_id: Annotated[str, typer.Argument(help="Parent run ID")],
    task: Annotated[str, typer.Argument(help="New task for continuation")],
    workspace: Annotated[
        Optional[str], typer.Option("--workspace", help="Workspace path or name")
    ] = None,
) -> None:
    """Continue a completed run with a new task."""
    asyncio.run(_run_continue_async(run_id, task, workspace))


async def _run_continue_async(run_id: str, task: str, workspace: Optional[str]) -> None:
    try:
        body = {"task": task, "parent_run_id": run_id}
        if workspace:
            body["workspace_id"] = workspace
        run = await api_post("/api/v1/runs", body)
        console.print(f"[green]Continued run[/green] {run['id'][:8]}... from {run_id[:8]}...")
        await stream_run_events(run["id"], state.json_output)
    except Exception as e:
        handle_error(e, f"continuing run {run_id}")


# --- Chat command --------------------------------------------------------


chat_app = typer.Typer(help="Streaming chat with a model")
app.add_typer(chat_app, name="chat")


@chat_app.command()
def chat_start(
    model: Annotated[
        Optional[str], typer.Option("--model", "-m", help="Provider/model to use")
    ] = None,
    provider: Annotated[
        Optional[str], typer.Option("--provider", "-p", help="Provider ID")
    ] = None,
) -> None:
    """Start an interactive streaming chat session."""
    asyncio.run(_chat_start_async(model, provider))


async def _chat_start_async(model: Optional[str], provider_id: Optional[str]) -> None:
    # First, find or create a provider
    if not provider_id:
        providers = await api_get("/api/v1/providers")
        if not providers:
            console.print("[red]No providers configured. Add one with `agentforge providers add`[/red]")
            return
        # Use first provider by default
        provider_id = providers[0]["id"]
        console.print(f"Using provider: {providers[0]['name']} ({providers[0]['model']})")

    # Create chat
    chat = await api_post("/api/v1/chats", {"provider_id": provider_id, "title": "CLI Chat"})
    chat_id = chat["id"]
    console.print(f"[green]Chat started[/green] (ID: {chat_id[:8]}...). Type 'exit' to quit.\n")

    # Streaming chat loop
    client = get_client()
    while True:
        try:
            user_input = Prompt.ask("[bold cyan]You[/bold cyan]")
        except (KeyboardInterrupt, EOFError):
            console.print("\n[yellow]Exiting chat[/yellow]")
            break

        if user_input.lower() in ("exit", "quit", "q"):
            break

        if not user_input.strip():
            continue

        # Stream the response
        console.print("[bold green]Agent[/bold green]: ", end="")
        try:
            async with client.stream(
                "POST",
                f"/api/v1/chats/{chat_id}/messages/stream",
                json={"content": user_input},
            ) as response:
                response.raise_for_status()
                full_response = ""
                async for line in response.aiter_lines():
                    if not line or not line.startswith("data: "):
                        continue
                    import json as json_lib
                    try:
                        data = json_lib.loads(line[6:])
                    except json_lib.JSONDecodeError:
                        continue

                    if data.get("type") == "delta":
                        text = data.get("data", {}).get("text", "")
                        console.print(text, end="")
                        full_response += text
                    elif data.get("type") == "done":
                        console.print()  # newline
                        break
                    elif data.get("type") == "error":
                        console.print(f"\n[red]Error:[/red] {data.get('data', {}).get('message')}")
                        break
        except Exception as e:
            console.print(f"\n[red]Error:[/red] {e}")


# --- Providers command ---------------------------------------------------


providers_app = typer.Typer(help="Manage providers")
app.add_typer(providers_app, name="providers")


@providers_app.command("list")
def providers_list() -> None:
    """List all providers."""
    asyncio.run(_providers_list_async())


async def _providers_list_async() -> None:
    try:
        providers = await api_get("/api/v1/providers")
        if state.json_output:
            print_json(providers)
        else:
            rows = []
            for p in providers:
                rows.append({
                    "ID": p["id"][:8] + "...",
                    "Name": p["name"],
                    "Kind": p["kind"],
                    "Model": p["model"],
                    "Base URL": p["base_url"],
                })
            print_table(rows, ["ID", "Name", "Kind", "Model", "Base URL"], "Providers")
    except Exception as e:
        handle_error(e, "listing providers")


@providers_app.command("add")
def providers_add(
    name: Annotated[str, typer.Option("--name", "-n", prompt=True, help="Provider name")],
    kind: Annotated[
        str, typer.Option("--kind", "-k", prompt=True, help="Provider kind (openai_compatible, anthropic, litellm)")
    ] = "openai_compatible",
    base_url: Annotated[str, typer.Option("--base-url", "-u", prompt=True, help="API base URL")] = "https://api.openai.com/v1",
    model: Annotated[str, typer.Option("--model", "-m", prompt=True, help="Model name")] = "gpt-4o-mini",
    api_key: Annotated[
        Optional[str], typer.Option("--api-key", "-k", prompt=True, hide_input=True, help="API key")
    ] = None,
) -> None:
    """Add a new provider."""
    asyncio.run(_providers_add_async(name, kind, base_url, model, api_key))


async def _providers_add_async(name: str, kind: str, base_url: str, model: str, api_key: Optional[str]) -> None:
    try:
        body = {"name": name, "kind": kind, "base_url": base_url, "model": model}
        if api_key:
            body["api_key"] = api_key
        provider = await api_post("/api/v1/providers", body)
        console.print(f"[green]Provider added[/green]: {provider['id'][:8]}... ({provider['name']})")
    except Exception as e:
        handle_error(e, "adding provider")


@providers_app.command("test")
def providers_test(
    provider_id: Annotated[str, typer.Argument(help="Provider ID")],
) -> None:
    """Test a provider connection."""
    asyncio.run(_providers_test_async(provider_id))


async def _providers_test_async(provider_id: str) -> None:
    try:
        result = await api_post(f"/api/v1/providers/{provider_id}/test", {})
        if result.get("ok"):
            console.print(f"[green]✓[/green] Connection OK ({result.get('latency_ms')}ms)")
        else:
            console.print(f"[red]✗[/red] Connection failed: {result.get('message')}")
        if state.json_output:
            print_json(result)
    except Exception as e:
        handle_error(e, f"testing provider {provider_id}")


@providers_app.command("remove")
def providers_remove(
    provider_id: Annotated[str, typer.Argument(help="Provider ID")],
    force: Annotated[bool, typer.Option("--force", "-f", help="Skip confirmation")] = False,
) -> None:
    """Remove a provider."""
    asyncio.run(_providers_remove_async(provider_id, force))


async def _providers_remove_async(provider_id: str, force: bool) -> None:
    if not force:
        confirm = typer.confirm(f"Delete provider {provider_id}?")
        if not confirm:
            return
    try:
        await api_delete(f"/api/v1/providers/{provider_id}")
        console.print(f"[green]Provider deleted[/green]: {provider_id}")
    except Exception as e:
        handle_error(e, f"removing provider {provider_id}")


# --- Agents command ------------------------------------------------------


agents_app = typer.Typer(help="Manage agents")
app.add_typer(agents_app, name="agents")


@agents_app.command("list")
def agents_list() -> None:
    """List all agents."""
    asyncio.run(_agents_list_async())


async def _agents_list_async() -> None:
    try:
        agents = await api_get("/api/v1/agents")
        if state.json_output:
            print_json(agents)
        else:
            rows = []
            for a in agents:
                rows.append({
                    "ID": a["id"][:8] + "...",
                    "Name": a["name"],
                    "Role": a["role"],
                    "Provider": a.get("provider_id", "")[:8] + "..." if a.get("provider_id") else "",
                    "Tools": ", ".join(a.get("tools", [])) or "—",
                })
            print_table(rows, ["ID", "Name", "Role", "Provider", "Tools"], "Agents")
    except Exception as e:
        handle_error(e, "listing agents")


# --- Workflows command ---------------------------------------------------


workflows_app = typer.Typer(help="Manage workflows")
app.add_typer(workflows_app, name="workflows")


@workflows_app.command("list")
def workflows_list() -> None:
    """List all workflows."""
    asyncio.run(_workflows_list_async())


async def _workflows_list_async() -> None:
    try:
        workflows = await api_get("/api/v1/workflows")
        if state.json_output:
            print_json(workflows)
        else:
            rows = []
            for w in workflows:
                rows.append({
                    "ID": w["id"][:8] + "...",
                    "Name": w["name"],
                    "Description": w.get("description", "")[:50],
                    "Nodes": len(w.get("nodes", [])),
                    "Delegation": "Yes" if w.get("delegation") else "No",
                })
            print_table(rows, ["ID", "Name", "Description", "Nodes", "Delegation"], "Workflows")
    except Exception as e:
        handle_error(e, "listing workflows")


# --- Skills command ------------------------------------------------------


skills_app = typer.Typer(help="Manage skills")
app.add_typer(skills_app, name="skills")


@skills_app.command("list")
def skills_list() -> None:
    """List installed skills."""
    asyncio.run(_skills_list_async())


async def _skills_list_async() -> None:
    try:
        skills = await api_get("/api/v1/skills")
        if state.json_output:
            print_json(skills)
        else:
            rows = []
            for s in skills:
                rows.append({
                    "ID": s["id"][:8] + "...",
                    "Name": s["name"],
                    "Source": s.get("source", ""),
                    "Description": s.get("description", "")[:60],
                })
            print_table(rows, ["ID", "Name", "Source", "Description"], "Skills")
    except Exception as e:
        handle_error(e, "listing skills")


# --- Workspaces command --------------------------------------------------


workspaces_app = typer.Typer(help="Manage workspaces")
app.add_typer(workspaces_app, name="workspaces")


@workspaces_app.command("list")
def workspaces_list() -> None:
    """List all workspaces."""
    asyncio.run(_workspaces_list_async())


async def _workspaces_list_async() -> None:
    try:
        workspaces = await api_get("/api/v1/workspaces")
        if state.json_output:
            print_json(workspaces)
        else:
            rows = []
            for w in workspaces:
                rows.append({
                    "ID": w["id"][:8] + "...",
                    "Name": w["name"],
                    "Path": w["path"],
                    "Default": "★" if w.get("is_default") else "",
                })
            print_table(rows, ["ID", "Name", "Path", "Default"], "Workspaces")
    except Exception as e:
        handle_error(e, "listing workspaces")


# --- Settings command ----------------------------------------------------


settings_app = typer.Typer(help="Manage settings")
app.add_typer(settings_app, name="settings")


@settings_app.command("permissions")
def settings_permissions(
    files: Annotated[Optional[str], typer.Option("--files", help="files permission (ask/auto/off)")] = None,
    commands: Annotated[Optional[str], typer.Option("--commands", help="commands permission (ask/auto/off)")] = None,
    github: Annotated[Optional[str], typer.Option("--github", help="github permission (ask/auto/off)")] = None,
) -> None:
    """View or set default permissions."""
    asyncio.run(_settings_permissions_async(files, commands, github))


async def _settings_permissions_async(files: Optional[str], commands: Optional[str], github: Optional[str]) -> None:
    try:
        if files or commands or github:
            # Get current permissions first
            current = await api_get("/api/v1/settings/permissions")
            if files:
                current["files"] = files
            if commands:
                current["commands"] = commands
            if github:
                current["github"] = github
            result = await api_put("/api/v1/settings/permissions", current)
            console.print("[green]Permissions updated[/green]")
        else:
            result = await api_get("/api/v1/settings/permissions")

        if state.json_output:
            print_json(result)
        else:
            console.print(Panel(
                f"Files: {result.get('files', 'ask')}\n"
                f"Commands: {result.get('commands', 'ask')}\n"
                f"GitHub: {result.get('github', 'ask')}",
                title="Default Permissions",
                border_style="cyan",
            ))
    except Exception as e:
        handle_error(e, "managing permissions")


# --- Entry point ---------------------------------------------------------


def cli_main() -> None:
    """Main entry point for the CLI."""
    try:
        app()
    finally:
        # Clean up the client
        if state.client:
            asyncio.run(close_client())


if __name__ == "__main__":
    cli_main()