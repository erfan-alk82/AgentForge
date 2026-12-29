"""Shareable agent packages: the file format, validation and signatures (#29).

A package is one JSON document: agents, the skills they use, optional workflows that
connect them, evaluation tests and a changelog. A signed package wraps that document
with an SSH signature:

    {"package": "<manifest JSON as a string>", "signature": {"public_key": ..., "value": ...}}

Signing and verifying are done by OpenSSH (`ssh-keygen -Y`); there is no cryptography
implemented here. See docs/guides/agent-packages.md.

Command line:
    python -m agentforge.packages sign manifest.json ~/.ssh/id_ed25519 > agent.agentpkg.json
    python -m agentforge.packages verify agent.agentpkg.json
"""

from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

from agentforge.agent.graph import MAX_STAGES, topological_order
from agentforge.agent.tools import TOOLS_BY_NAME
from agentforge.errors import AppError
from agentforge.models import AgentRole, ModelParams, ModelRequirements, Permissions

FORMAT = "agentforge-package/v1"
NAMESPACE = "agentforge-package"
MAX_BYTES = 2 * 1024 * 1024
KEYGEN_TIMEOUT_S = 15.0
PUBLIC_KEY = re.compile(
    r"^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp(256|384|521)) ([A-Za-z0-9+/]+={0,2})$"
)

Key = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]{0,59}$")]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Version = Annotated[
    str, StringConstraints(pattern=r"^\d+\.\d+\.\d+(-[0-9A-Za-z.-]+)?$", max_length=40)
]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EvalCase(_Strict):
    name: Name
    prompt: str = Field(min_length=1, max_length=4000)
    # Text the reply must contain, and must not contain. Compared without case.
    expect: list[str] = Field(default_factory=list, max_length=20)
    reject: list[str] = Field(default_factory=list, max_length=20)


class PackagedSkill(_Strict):
    key: Key
    name: Name
    description: str = Field(default="", max_length=500)
    body: str = Field(min_length=1, max_length=100_000)


class PackagedAgent(_Strict):
    key: Key
    name: Name
    role: AgentRole
    description: str = Field(default="", max_length=300)
    instructions: str = Field(default="", max_length=4000)
    tools: list[str] = Field(default_factory=list, max_length=30)
    max_steps: int = Field(default=25, ge=1, le=100)
    requirements: ModelRequirements = Field(default_factory=ModelRequirements)
    params: ModelParams = Field(default_factory=ModelParams)
    skills: list[Key] = Field(default_factory=list, max_length=12)
    # What the author suggests for a task's approval settings. Shown, never applied.
    permissions: Permissions = Field(default_factory=Permissions)
    evals: list[EvalCase] = Field(default_factory=list, max_length=50)


class PackagedNode(_Strict):
    id: Key
    agent: Key
    job: str = Field(default="", max_length=2000)


class PackagedEdge(_Strict):
    source: Key
    target: Key


class PackagedWorkflow(_Strict):
    key: Key
    name: Name
    description: str = Field(default="", max_length=300)
    delegation: bool = True
    nodes: list[PackagedNode] = Field(min_length=1, max_length=MAX_STAGES)
    edges: list[PackagedEdge] = Field(default_factory=list, max_length=64)


class NeededServer(_Strict):
    """An MCP server the package expects. A name and tool names only: never a command or key."""

    name: Name
    tools: list[Annotated[str, StringConstraints(min_length=1, max_length=120)]] = Field(
        default_factory=list, max_length=100
    )


class Needs(_Strict):
    mcp_servers: list[NeededServer] = Field(default_factory=list, max_length=20)


class ChangelogEntry(_Strict):
    version: Version
    notes: str = Field(max_length=4000)


class Manifest(_Strict):
    format: Literal["agentforge-package/v1"]
    name: Key
    version: Version
    description: str = Field(default="", max_length=500)
    author: str = Field(default="", max_length=200)
    license: str = Field(default="", max_length=100)
    changelog: list[ChangelogEntry] = Field(default_factory=list, max_length=200)
    agents: list[PackagedAgent] = Field(min_length=1, max_length=20)
    skills: list[PackagedSkill] = Field(default_factory=list, max_length=40)
    workflows: list[PackagedWorkflow] = Field(default_factory=list, max_length=10)
    # What the person has to set up themselves; nothing here is installed or started.
    needs: Needs = Field(default_factory=Needs)

    @model_validator(mode="after")
    def _references(self) -> Manifest:
        agents = _unique("agent", [a.key for a in self.agents])
        skills = _unique("skill", [s.key for s in self.skills])
        _unique("workflow", [w.key for w in self.workflows])
        for agent in self.agents:
            unknown = sorted(set(agent.tools) - TOOLS_BY_NAME.keys())
            if unknown:
                raise ValueError(f"agent '{agent.key}' uses unknown tools: {', '.join(unknown)}")
            missing = sorted(set(agent.skills) - skills)
            if missing:
                raise ValueError(f"agent '{agent.key}' uses missing skills: {', '.join(missing)}")
        for flow in self.workflows:
            nodes = _unique(f"step in '{flow.key}'", [n.id for n in flow.nodes])
            for node in flow.nodes:
                if node.agent not in agents:
                    raise ValueError(f"workflow '{flow.key}' uses a missing agent: {node.agent}")
            topological_order(sorted(nodes), [(e.source, e.target) for e in flow.edges])
        return self


def _unique(kind: str, keys: list[str]) -> set[str]:
    found = set(keys)
    if len(found) != len(keys):
        raise ValueError(f"two entries of kind {kind} share a key")
    return found


SignatureStatus = Literal["unsigned", "valid", "invalid", "unverifiable"]


@dataclass(frozen=True)
class Opened:
    """A parsed package. `digest` identifies the exact bytes that were reviewed."""

    manifest: Manifest
    digest: str
    signature: SignatureStatus
    fingerprint: str | None


def open_package(document: str) -> Opened:
    """Parse, validate and verify a package document. Raises AppError if it is unusable."""
    raw = document.encode("utf-8")
    if len(raw) > MAX_BYTES:
        raise AppError("package_too_large", "A package can be at most 2 MB.")
    outer = _json(document)
    status: SignatureStatus = "unsigned"
    fingerprint = None
    body = document
    if isinstance(outer, dict) and "package" in outer:
        body = outer["package"]
        if not isinstance(body, str):
            raise AppError("package_invalid", "'package' must be the manifest as a string.")
        signature = outer.get("signature")
        if signature is not None:
            status, fingerprint = verify_signature(body, signature)
        data = _json(body)
    else:
        data = outer
    try:
        manifest = Manifest.model_validate(data)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc']) or 'package'}: {e['msg']}"
            for e in exc.errors()[:5]
        )
        raise AppError("package_invalid", f"This is not a valid package. {problems}") from exc
    return Opened(manifest, hashlib.sha256(raw).hexdigest(), status, fingerprint)


def _json(text: str) -> Any:
    try:
        return json.loads(text)
    except (ValueError, RecursionError) as exc:
        raise AppError("package_invalid", "The package is not valid JSON.") from exc


def key_fingerprint(public_key: str) -> str | None:
    match = PUBLIC_KEY.match(public_key)
    if match is None:
        return None
    try:
        blob = base64.b64decode(match.group(3), validate=True)
    except binascii.Error:
        return None
    digest = base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip("=")
    return f"SHA256:{digest}"


def verify_signature(body: str, signature: Any) -> tuple[SignatureStatus, str | None]:
    if not isinstance(signature, dict):
        return "invalid", None
    public_key, value = signature.get("public_key"), signature.get("value")
    if not isinstance(public_key, str) or not isinstance(value, str):
        return "invalid", None
    fingerprint = key_fingerprint(public_key)  # also rejects anything but one plain key
    if fingerprint is None:
        return "invalid", None
    keygen = shutil.which("ssh-keygen")
    if keygen is None:
        return "unverifiable", fingerprint
    with tempfile.TemporaryDirectory(prefix="agentforge-verify-") as folder:
        signers = Path(folder) / "allowed_signers"
        signature_file = Path(folder) / "package.sig"
        signers.write_text(f"signer {public_key}\n", encoding="ascii", newline="\n")
        signature_file.write_text(value, encoding="utf-8", newline="\n")
        command = [keygen, "-Y", "verify", "-f", str(signers), "-I", "signer"]
        command += ["-n", NAMESPACE, "-s", str(signature_file)]
        try:
            done = subprocess.run(
                command,
                input=body.encode("utf-8"),
                capture_output=True,
                timeout=KEYGEN_TIMEOUT_S,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return "unverifiable", fingerprint
    return ("valid" if done.returncode == 0 else "invalid"), fingerprint


def sign(manifest_json: str, key_path: Path) -> str:
    """A signed package document for `manifest_json`, using an SSH private key."""
    open_package(manifest_json)  # never sign something that will not install
    keygen = shutil.which("ssh-keygen")
    if keygen is None:
        raise AppError("ssh_keygen_missing", "ssh-keygen (OpenSSH) is needed to sign packages.")
    with tempfile.TemporaryDirectory(prefix="agentforge-sign-") as folder:
        data = Path(folder) / "manifest.json"
        data.write_bytes(manifest_json.encode("utf-8"))
        # stdin/stdout stay attached so ssh-keygen can ask for the key's passphrase.
        done = subprocess.run(
            [keygen, "-Y", "sign", "-f", str(key_path), "-n", NAMESPACE, str(data)],
            stdout=sys.stderr,
            check=False,
        )
        if done.returncode != 0:
            raise AppError("sign_failed", "ssh-keygen could not sign the package.")
        value = data.with_name("manifest.json.sig").read_text(encoding="utf-8")
    public = subprocess.run(
        [keygen, "-y", "-f", str(key_path)], stdout=subprocess.PIPE, text=True, check=False
    )
    if public.returncode != 0:
        raise AppError("sign_failed", "ssh-keygen could not read the public key.")
    public_key = " ".join(public.stdout.split()[:2])
    envelope = {"package": manifest_json, "signature": {"public_key": public_key, "value": value}}
    return json.dumps(envelope, indent=2)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sign or verify an AgentForge agent package.")
    commands = parser.add_subparsers(dest="command", required=True)
    signer = commands.add_parser("sign", help="print a signed package for a manifest")
    signer.add_argument("manifest", type=Path)
    signer.add_argument("key", type=Path, help="SSH private key")
    checker = commands.add_parser("verify", help="validate a package and check its signature")
    checker.add_argument("package", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "sign":
            print(sign(args.manifest.read_text(encoding="utf-8"), args.key.expanduser()))
            return 0
        opened = open_package(args.package.read_text(encoding="utf-8"))
    except (AppError, OSError) as exc:
        print(f"error: {getattr(exc, 'message', exc)}", file=sys.stderr)
        return 1
    who = f" by {opened.fingerprint}" if opened.fingerprint else ""
    print(f"{opened.manifest.name} {opened.manifest.version}: signature {opened.signature}{who}")
    return 0 if opened.signature in ("valid", "unsigned") else 1


if __name__ == "__main__":
    raise SystemExit(main())
