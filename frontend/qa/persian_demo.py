"""Offline, deterministic OpenAI test double. Run on an isolated test network."""
import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PARAGRAPHS = [
    "🌱 ۱۲۳… سَلام! فایل‌های AgentForge آماده‌اند.",
    "English paragraph with کلمه فارسی and a [link](https://example.org/docs).",
    "برای اجرا از `git status` در مسیر `C:\\work\\پروژه` استفاده کنید.",
    "> تغییرات را قبل از انتشار بررسی کنید.",
    "- بررسی نسخه 1.4.0\n- Run tests",
    "| نام | Status |\n| --- | --- |\n| پروژهٔ من | Ready |",
    "```diff\n- old\n+ new // تغییر\n```",
    "آزمایش شکستن خطوط " + "AgentForge_۱۲۳" * 14,
]


class PersianDemo(BaseHTTPRequestHandler):
    def reply(self, value):
        body = json.dumps(value).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.reply({"object": "list", "data": [{"id": "persian-demo", "object": "model"}]})

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if not request.get("stream"):
            self.reply({"choices": [{"message": {"role": "assistant", "content": "\n\n".join(PARAGRAPHS)}}]})
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for index, text in enumerate(PARAGRAPHS):
            chunk = ("\n\n" if index else "") + text
            event = {"choices": [{"delta": {"content": chunk}}]}
            self.wfile.write(("data: " + json.dumps(event) + "\n\n").encode())
            self.wfile.flush()
            time.sleep(0.3)
        self.wfile.write(b"data: [DONE]\n\n")


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 9090), PersianDemo).serve_forever()
