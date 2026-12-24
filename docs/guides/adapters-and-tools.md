# Adding a provider adapter or a tool

For contributors. Before writing code, check that configuration is not enough: any
OpenAI-compatible service needs only a provider entry, many others work through the optional
LiteLLM adapter ([providers](providers.md)), and outside tools can be added as
[MCP servers](mcp.md).

## Provider adapters

Adapters live in `backend/agentforge/providers/`. Agents and chat only see the neutral types
in `base.py` (`Message`, `ToolSpec`, `ToolCall`, `AssistantTurn`, `Usage`, `ProviderError`).

An adapter has two methods:

- `chat(messages, tools) -> AssistantTurn`: one whole model turn, used by agents
  (the `ChatProvider` protocol).
- `stream(messages)`: yields `StreamChunk`s of text and, when known, token usage, used by
  chat (`streaming.py`).

Rules:

- Use `post_json` and `stream_events` where you can. They retry transient failures a bounded
  number of times and turn HTTP errors into `ProviderError`s, including the difference
  between a short rate limit and a used-up quota, which fallbacks depend on.
- `ProviderError` messages are shown to users. Never put a key, header or raw request in one.
- Report token usage; budgets rely on it.
- Do not add retries, budgets or fallbacks inside the adapter; wrappers around it do that.
- A new dependency needs a reason, and should be an optional group like `litellm`.

To add a new kind:

1. Add it to `ProviderKind` in `models.py`.
2. Construct it in `build_provider` (`providers/__init__.py`).
3. Check the request validation in `api/schemas.py` (`ProviderCreate`).
4. Add it to `ProviderKind` in `frontend/src/api/types.ts` and to `ProviderForm.tsx`.
5. Optionally describe its models in `provider_registry.json`.
6. Test with a fake HTTP transport, as `backend/tests/test_providers.py` does. Tests must not
   need a paid API.

## Tools

A tool is a `Tool` (`agent/tool_base.py`): a name, a description for the model, a JSON
Schema for its arguments, `requires_approval`, an async `handler(workspace, args)` and an
optional `preview` shown before approval. Core tools are in `agent/tools.py`
(`CORE_TOOLS`), GitHub tools in `agent/github_tools.py`.

Safety is decided by the application, never by the model's instructions:

- **`requires_approval` is the safety switch.** A tool that changes anything must set it.
  A core tool without it counts as read-only and is given to planners and reviewers.
- Check how `agent/permissions.py` classifies it. An approval tool that is not a command,
  GitHub or MCP tool is treated as a file change, so the "file changes" setting covers it.
- Reach files only through the `Workspace`, which keeps paths inside the folder. Validate
  every argument (`string_arg`), and bound input and output sizes.
- A `preview` must not change anything.
- Tool output is untrusted text. Do not let it reach a shell or a secret store.
- Core tools are also run by [device runners](device-runners.md), so test that path.

Add tests next to `backend/tests/test_workspace.py` or the closest existing file,
including a refused path and a rejected approval.
