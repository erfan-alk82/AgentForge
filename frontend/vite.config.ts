import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import react from "@vitejs/plugin-react";
import type { ProxyOptions } from "vite";
import { defineConfig } from "vitest/config";

const API_TARGET = process.env.AGENTFORGE_API_URL ?? "http://127.0.0.1:8000";
// Loopback by default; the dev container sets 0.0.0.0 (its port is published on 127.0.0.1 only).
const DEV_HOST = process.env.VITE_DEV_HOST ?? "127.0.0.1";

// The backend writes a new token at every launch (local mode, ADR 0016). The dev server
// attaches it, so it never reaches the browser. In users mode there is no file.
const TOKEN_FILE =
  process.env.AGENTFORGE_TOKEN_FILE ?? resolve(__dirname, "../backend/data/auth-token");

function localToken(): string {
  try {
    return readFileSync(TOKEN_FILE, "utf-8").trim();
  } catch {
    return "";
  }
}

const api: ProxyOptions = {
  target: API_TARGET,
  changeOrigin: false,
  configure: (proxy) => {
    proxy.on("proxyReq", (request) => {
      const token = localToken();
      if (token) request.setHeader("Authorization", `Bearer ${token}`);
    });
  },
};

export default defineConfig({
  plugins: [react()],
  server: {
    host: DEV_HOST,
    port: 5173,
    proxy: {
      // Same-origin in the browser; the dev server forwards to FastAPI.
      "/api": api,
      // The API reference needs the token too, so open it through this server.
      "/docs": api,
      "/openapi.json": api,
      "/health": { target: API_TARGET },
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    css: false,
  },
});
