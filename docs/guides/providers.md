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

## Budgets and rate limits

Each provider can have limits (**AI providers → edit → Budgets and rate limit**). An empty field
means no limit.

| Limit | What happens |
| --- | --- |
| Requests per minute | Calls wait for a free slot in a one-minute window, shared by all tasks and chats. |
| Tokens per day, cost per day | Once today's usage reaches the budget, the task stops before its next model call. Days are UTC. |
| Tokens per task, cost per task | The same, counted for one task only. |

The task stops with a message that names the provider, the budget and how far it went, for
example "OpenAI's daily token budget is used up (5,100 of 4,000 tokens today)". Its result so
far is kept, so you can raise the budget and continue the task.

A few things to know:

- Budgets are checked **before** each call. The call's input is estimated from its length
  (about 4 characters per token), and a call whose input alone would pass a budget is not sent;
  the task stops with "… would be passed by the next model call". A reply's size is unknown
  until it arrives, so a reply can still take a budget past its limit. Recorded usage always
  comes from the provider's own counts. The estimate takes about 0.3 ms for a 200,000-character
  request (`backend/benchmarks/bench_estimate.py`), so it needs no tokenizer.
- Cost budgets need the model's prices, either from the registry or set under **Set your own
  values**. Otherwise saving is refused; use a token budget instead.
- Connection tests ignore budgets, so you can always check a provider.

Every model call is recorded per provider per day, with or without limits. **Monitoring → Budgets
today** shows today's calls, tokens and cost against each daily budget.

## Free tiers, quotas and fallbacks

Free tiers, trial credit and rate limits are set by each provider and can change or end at any
time. AgentForge never assumes they are unlimited or permanent:

| Provider answer | What AgentForge does |
| --- | --- |
| 429 for a short limit (requests or tokens per minute) | Waits (using `Retry-After` when given) and retries up to twice. |
| 429 for a lasting quota (daily caps, `insufficient_quota`, or a wait over a minute) | Doesn't retry; the error says which quota ran out and when it resets, if the provider says. |
| 402 (no credit or billing) | Doesn't retry. |

The quota's name comes from the provider: rate-limit headers (`x-ratelimit-remaining-*`,
`anthropic-ratelimit-*`) or the error body (for example Gemini's
`GenerateRequestsPerDayPerProjectPerModel-FreeTier`).

**Fallback.** In the provider's form, set **When its quota runs out, switch to**. When a task's
model call fails with a used-up quota, no credit, a rate limit that outlasted the retries, or a
used-up budget (see above), the agent carries on with the fallback for the rest of the task.
The timeline shows the switch and which quota ran out. Fallbacks can chain (free tier, then
paid, then local), and each provider is tried once per agent. Chats stay on the model you picked
and show the error instead. Deleting a provider clears it as anyone's fallback.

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
- Providers also accept and return `limits`: `requests_per_minute`, `tokens_per_day`,
  `cost_per_day`, `tokens_per_run` and `cost_per_run`.
- Providers also accept and return `fallback_provider_id` (another provider's id, or null).
- `GET /api/v1/monitoring/budgets`: today's usage per provider with its `limits` (UTC `day`).

## Updating the registry

Edit `provider_registry.json` and run `uv run pytest tests/test_provider_registry.py`. Every
model must name a vendor listed under `vendors`, and that vendor needs a `prices_as_of` date.
Only add values the vendor documents.

## Model settings per agent

Open an agent under **Agents & workflows** to set how it calls its model. Empty fields
use the provider's defaults.

| Setting | Effect |
| --- | --- |
| Temperature | Sent as-is (0-2). Anthropic accepts 0-1, so higher values are clamped. |
| Max output tokens | `max_tokens` (`max_completion_tokens` on api.openai.com). |
| Context limit | Upper bound for a request, estimated at about 4 characters per token. |
| When over the limit | Drop the oldest exchanges, shorten old tool output first, or stop. The task itself and the latest exchange are never dropped. |
| Reasoning effort | Sent to OpenAI-compatible and LiteLLM models. Not sent to Anthropic. |

**Run test prompt** makes one call without tools using the settings on screen, saved or
not. It counts against the provider's budget.

## Health, fallback order and circuit breaking

Each provider on the **AI providers** page shows its health. It comes from the calls
your tasks make and from a probe every 5 minutes that lists the provider's models
(no tokens used). Set `AGENTFORGE_HEALTH_INTERVAL_S` to change the interval, or to `0`
to turn the probe off. LiteLLM providers are not probed.

An agent moves to a fallback when its provider times out, is unreachable, returns a
server error, is rate limited after retries, or is out of quota, credit or budget.
Bad requests and authentication errors do not trigger a fallback.

The order is: the agent's own **Fallback order** (up to 5), then the fallback set on the
provider. An agent that requires a **local** model never falls back to a remote one.

After 3 outage failures in a row a provider is paused for 60 seconds, so tasks go to
the fallback at once instead of waiting for another timeout. After that, one call is
let through to see whether it is back.
