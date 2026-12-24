# ADR 0039: Isolating the commands agents run

- **Status:** Accepted (issue #19)
- **Date:** 2026-12-24

## Context

Outside Docker a command runs as your user, with your files, network and environment. Approvals
and command analysis (ADR 0030, ADR 0034) decide *whether* it runs, not what it can do once it
does. The threats are in the [security model](../architecture/security-model.md).

The base installation must keep working without Docker or Rust, on Windows, Linux and macOS,
and git, package managers and test runners must keep working inside a workspace.

A related defect: a timeout stopped only the shell, not what it had started, and cancelling a
task did not stop its command at all.

## Options

| Option | Protects against | Does not protect against | Windows | Linux | macOS | Needs |
| --- | --- | --- | --- | --- | --- | --- |
| Process group or job object | Leftover processes after timeout or cancel | Any access to files or network | Job object | Process group | Process group | Nothing |
| Container per run | Files outside the mounts, the host's environment, network if cut, resource exhaustion | Harm to the mounted workspace; kernel or runtime flaws | Linux container in a VM | Native | Linux container in a VM | Docker or Podman, and an image with the project's tools |
| bubblewrap | Files outside the bound paths; all network if cut | Resource use; network by host name | No | Yes, where unprivileged user namespaces are allowed | No | `bwrap` installed |
| Landlock | File access outside an allow-list; newer kernels also TCP ports | Resource use; most network traffic rules | No | Kernel 5.13+ | No | A launcher that applies the rules before the command |
| Restricted user | Files that account cannot read | The network; anything the account can reach | Possible | Possible | Possible | Administrator rights; separate credentials and caches |
| Windows AppContainer | Files and network not granted to it | Harm to granted folders | Yes | No | No | Permission changes on folders; many developer tools need more |
| `sandbox-exec` | Files and network, by profile | Resource use | No | No | Deprecated by Apple | Nothing |

Two controls are features of these options rather than options of their own:

- **Network policy.** Cutting all network is enforceable (container, bubblewrap) but stops
  installs and fetches. Allowing only some hosts needs a proxy, which holds only when every
  other route is cut.
- **Filesystem allow-lists.** AgentForge's path checks bind its file tools. For a command, only
  the operating system can enforce a list.

## Decision

1. **First step, in this change:** run each command in its own process group (Linux, macOS) or
   job object (Windows) and stop the whole tree on timeout and cancel. It uses the standard
   library only (`ctypes` for job objects), works on all three systems with nothing to install,
   changes nothing for commands that finish, fixes the defect above, and can be tested in CI.
   Any later sandbox needs the same control over the command's processes.
2. **Say what is missing.** `/api/v1/status` reports `command_sandbox: "none"`; Monitoring and
   `agentforge doctor` show it.
3. **Next, in order:** pass commands an allow-listed environment (compatibility decision
   needed); optional bubblewrap on Linux when present, off by default, reported as active only
   after a probe shows it works; then an optional container per run.
4. **No Rust launcher now.** Job objects and process groups need no native code, and
   containers and bubblewrap are existing launchers. A helper of our own would be new
   security-critical code, and the base installation could not depend on it. Revisit if
   Landlock or Windows filesystem isolation is wanted and cannot be done well from Python.

## Consequences

- A command that hangs or is cancelled no longer keeps running with its helpers.
- A command that finishes normally may still leave a background process running, as before.
- There is still no isolation. Commands on Auto stay as trusted as your user account.

## What stays open

- No filesystem or network restriction, and no CPU, memory or process limits.
- On Linux and macOS, a process that starts its own session leaves the group and survives.
- On Windows, if a job object cannot be used, `taskkill` follows parent links and can miss
  processes; the server log says when this happens.
- Work handed to a service (a container daemon, a scheduler, a remote shell) is outside the tree.
- If the AgentForge process is killed outright, running commands are not stopped.
- MCP servers and AgentForge's own git calls are not run this way.
- The tests run on Linux and Windows in CI; macOS shares the Linux code but is not tested.
