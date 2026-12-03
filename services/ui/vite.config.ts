/// <reference types="vitest" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In development the UI calls /api/v1 on its own origin and Vite forwards it to
// the gateway (GATEWAY_URL, default http://localhost:8001). In a container the
// API address comes from /config.js at runtime, never from the build.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/api": { target: process.env.GATEWAY_URL ?? "http://localhost:8001", changeOrigin: true },
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
  },
});
