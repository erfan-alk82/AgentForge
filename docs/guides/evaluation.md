# Comparing models on the task set

The evaluation harness runs the same small tasks on several models and compares success, cost
and time. It runs only when you start it. Design and limits:
[ADR 0038](../decisions/0038-evaluation-harness.md).

Create a `models.json` with the models to compare:

```json
{
  "models": [
    {
      "tier": "local",
      "name": "ollama",
      "base_url": "http://localhost:11434/v1",
      "model": "qwen3:8b"
    },
    {
      "tier": "mid",
      "name": "hosted",
      "base_url": "https://api.example.com/v1",
      "model": "some-model",
      "api_key_env": "EXAMPLE_API_KEY",
      "input_price": 0.5,
      "output_price": 1.5,
      "requests_per_minute": 20
    }
  ]
}
```

`tier` is `default`, `local`, `economy`, `mid` or `strong`. `kind` is `openai_compatible` (the
default), `anthropic` or `litellm`. Prices are USD per million tokens. The file holds the name of
the key's environment variable, never the key.

See what would run, without calling any model:

```bash
cd backend
uv run python -m agentforge.evals --models models.json --dry-run
```

Then run it:

```bash
uv run python -m agentforge.evals --models models.json --allow-remote --cost-limit 0.50
```

| Option             | Effect                                                              |
| ------------------ | ------------------------------------------------------------------- |
| `--allow-remote`   | Needed for any model that is not on this machine                    |
| `--cost-limit`     | Stops the evaluation before a call would pass this many USD         |
| `--run-model-code` | Adds the tasks that check the model's code by running it (see below) |
| `--repeat`         | Runs each task this many times per model                            |
| `--task`           | Runs only the named task; may be repeated                           |
| `--json`           | Also writes every run to a file                                     |

`--run-model-code` executes code the model wrote, as your user and without a sandbox. Use it
with models you trust, or inside a container or virtual machine.

The exit code is 0 when the evaluation finished, 2 when it did not start and 3 when the cost
limit stopped it. A finished evaluation exits with 0 even if tasks failed.
