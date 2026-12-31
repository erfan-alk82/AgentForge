# Persian text in AgentForge

Web, Docker and Tauri use the same Vite distribution. The locally bundled
Vazir variable face (vazir-font 30.1.0, weights 100–900) covers Arabic-script
prose in both themes. The license ships beside the WOFF2 file. The Latin
stack, brand artwork and monospace tokens stay independent.

| Surface | Direction boundary |
| --- | --- |
| Chat composer, task, follow-up, recovery instructions, search, settings | First strong character per editor or textarea paragraph |
| Streaming chat, history, intermediate messages and final answers | Each paragraph, including quoted and list content |
| Task labels, workspace and provider names, integration descriptions, plan summaries | Individual value inside its English container |
| Approvals, dialogs, errors, notifications, tooltip text | Isolate dynamic values from surrounding actions |
| Diffs, terminal output, code, identifiers, paths, links | Preserve literal order and copyable text |

Check offline with the built assets and no third-party network. Inspect the
rendered font for «می‌خواهم ۱۲۳، سَلام» in normal and bold, then check Latin
text, inline code and the AgentForge wordmark. Tauri loads frontend/dist
under its self-only default content policy.
