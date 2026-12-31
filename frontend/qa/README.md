# Persian rendering checks

Use a disposable local profile. Do not use a production chat. The browser test
sends one message to the fixture chat, uses an isolated headless clipboard and
writes four screenshots to the working directory.

1. Build the combined frontend from #275–277. Run python frontend/qa/persian_demo.py
   in a separate test container on the backend network with no published port.
2. Add an OpenAI-compatible provider pointing at http://persian-demo-262:9090/v1
   with model persian-demo. Create a task titled «گزارش پروژهٔ AgentForge» and a
   chat starting with «🌱 ۱۲۳، می‌خواهم گزارش پروژه را ببینم.» using this provider.
3. With Chrome and playwright-core installed, run
   node frontend/qa/persian.cjs http://127.0.0.1:8183 CHAT_ID RUN_ID
   using the IDs from the URLs. External requests are blocked by the test.
4. Compare the captured layouts. Review both themes in WebView2 on Windows,
   WKWebView on macOS and WebKitGTK on Linux. Check a workspace called
   «پروژهٔ من QA», search results, pause/continue, approval text and a tooltip.
   Verify the Persian text aligns right, English controls do not move, and
   terminal text and file paths retain their exact order when copied.
5. The installed desktop smoke test also checks both font weights from the
   local bundle and switching a native textarea between Persian and English.
   The smoke test alone does not verify visual appearance.
