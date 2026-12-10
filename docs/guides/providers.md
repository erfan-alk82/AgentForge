# Providers and the model registry

AgentForge talks to models through providers: OpenAI-compatible APIs (OpenAI, OpenRouter,
Groq, Ollama, LM Studio, …), Anthropic, and anything else through the optional LiteLLM
adapter. Add them under **AI providers**.

## What AgentForge knows about a model

`backend/agentforge/provider_registry.json` lists known providers (the presets in the
form) and known models with:

| Field | Meaning |
| --- | --- |
| `tool_calling` | Whether the model can call tools. Agents need this to read, edit or run anything. |
| `vision` | Whether the model accepts images. |
| `context_window`, `max_output_tokens` | Token limits. |
| `input_price`, `output_price` | List price in USD per million tokens on the vendor's own API. |

`null` means unknown, and the UI says "unknown" rather than guessing.

A provider's capabilities are resolved in this order:

1. **Your own values** set on the provider ("Set your own values" in the form). They always win.
2. **The registry entry** for the model. A host prefix such as `openai/` or `gemini/` is ignored
   when matching.
3. **Where it runs.** Local servers (`localhost`, `127.0.0.1`, `host.docker.internal`) cost
   nothing. Registry prices apply only when the model is reached on its vendor's own API or
   through LiteLLM. Through another host such as OpenRouter, or your own proxy, the price is
   that host's, so it shows as unknown until you enter it.

The form warns when a model has no tool calling (agents can only chat with it) or a context
window under 32K tokens.

## Picking a model by requirements

An agent can name what it needs instead of a fixed provider. In the agent editor, set
**Model → Pick by requirements** and choose any of:

- **Tool calling**: needed to read, edit and run things in the workspace.
- **Local only**: only providers on this machine (localhost, 127.0.0.1, ::1,
  host.docker.internal).
- **Context window**: a minimum size.
- **Max input price**: USD per 1M input tokens.

When a run starts, each such agent gets:

1. the task's own model, if it meets every requirement; otherwise
2. the cheapest configured provider that does (by input price, then the larger context window).

The choice and the reason appear in the run timeline ("Coder uses Local · llama3: Only provider
that meets local only; the task's model doesn't (not local)") and are stored with the run.

Unknown values never count as met, so a choice is never based on a guess. If no provider
qualifies, the run doesn't start; the error lists every provider and what it lacks, e.g.
"OpenAI: not local; DeepSeek: tool calling unknown". Set the missing value under the provider's
**Set your own values**, or relax the requirements.

## Prices change

Prices are list prices with an "as of" date and a link to the vendor's pricing page. They are
not live and can be out of date; free tiers and discounts are not included. Check the vendor's
page before relying on them, or enter your own prices on the provider.

## API

- `GET /api/v1/providers/registry`: presets, vendors and known models.
- `GET /api/v1/providers/registry/resolve?kind=…&base_url=…&model=…`: what a provider would
  be able to do, before you save it.
- Providers (`GET/POST/PUT /api/v1/providers`) accept `capabilities` (your own values) and
  return `overrides` (as saved) and `capabilities` (resolved, with `sources`, `warnings`,
  `prices_as_of`).

## Updating the registry

Edit `provider_registry.json` and run `uv run pytest tests/test_provider_registry.py`. Every
model must name a vendor listed under `vendors`, and that vendor needs a `prices_as_of` date.
Only add values the vendor documents.
