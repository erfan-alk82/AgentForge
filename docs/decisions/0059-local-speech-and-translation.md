# ADR 0059 • Local dictation and translation

Proposed for #292, part of #291. Desktop uses a new loopback port at
each launch (ADR 0058). Browser storage is scoped to the origin, including
the port. Relying on that cache alone can require another download on restart.

## Decision

Keep verified models in the AgentForge data directory. Download by model ID
only after the user accepts the size. Serve a same-origin manifest and files
to the engines. A shared installation can reuse a download across browsers
and keep the page's network policy restricted to its own origin. Direct
browser downloads would require allowing external hosts and redirects.

Keep the desktop session check, including for model files. Ask both packages
to support same-origin credentials for manifest and model requests in #293.
Their current credential-free requests would get a 401. Keep the host check
and authorize each download separately. Never send audio or translation
input to the model server.

Use tinyasr-react for streaming microphone transcription and tinytranslate.js
for translation between languages including English and Persian. Both are
Apache-2.0 and run locally in WebAssembly. Load each on demand. If a worker
or WebAssembly cannot start, keep the original text and normal editing
available and explain which feature is unavailable. Microphone denial
should disable only dictation. Do not fall back to a remote service.

## Preliminary probe

On Debian Linux (cloud VM, AMD EPYC 9V74), a disposable localhost page
loaded tinyasr-react 0.3.0 and tinytranslate.js 0.1.0 with their default
workers. Playwright supplied a simulated microphone and automatic permission.
The restricted run replayed both policy headers from frontend/nginx.conf.

| Chromium 156 headless | Microphone | English ASR | English to Persian |
| --- | --- | --- | --- |
| Current web headers | Permission denied | Worker failed to start | Worker failed to start |
| Control without headers | Capture allowed | Capture started | Hello → سلام |

The control isolates the policy problem. Keep production restrictions and
test same-origin worker and worklet URLs with WebAssembly enabled in #294.
A minified esbuild 0.28.2 browser bundle of the two factories and probe
code measured 3,999,653 bytes (1,417,889 gzip), excluding model downloads.
This is a standalone bundle estimate. The Vite production delta remains open.

A second run fed a looping 48 kHz WAV synthesized with FFmpeg Flite
("Hello world this is a test of speech recognition"). The first partial
word, "Hello", arrived 6.06 seconds after starting engine creation, including
model loading. Later words were inaccurate. Summed Chromium RSS from
`ps -C chromium -o rss=` was 807,240 KiB after the microphone check,
1,021,348 KiB with ASR running and 1,306,424 KiB after translation with ASR
still running. These snapshots include the restricted tab and may count
shared pages multiple times. They are not per-engine memory budgets.

## Remaining validation

Repeat on a laptop with a real permission prompt, including refusal.
Record Firefox, Docker web, Windows WebView2, macOS WKWebView and Linux
WebKitGTK separately. Verify recognition and translation after restart
before accepting this decision.
