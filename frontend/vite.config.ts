import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

const API_TARGET = process.env.AGENTFORGE_API_URL ?? "http://127.0.0.1:8000";
// Loopback by default; the dev container sets 0.0.0.0 (its port is published on 127.0.0.1 only).
const DEV_HOST = process.env.VITE_DEV_HOST ?? "127.0.0.1";

export default defineConfig({
  plugins: [react()],
  server: {
    host: DEV_HOST,
    port: 5173,
    proxy: {
      // Same-origin in the browser; the dev server forwards to FastAPI.
      "/api": { target: API_TARGET, changeOrigin: false },
      "/health": { target: API_TARGET },
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    css: false,
  },
});
