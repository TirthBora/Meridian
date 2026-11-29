import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import path from "node:path";

export default defineConfig({
  plugins: [react()],
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
    // The live suite talks to a running backend and can start agent runs; it
    // only runs via `pnpm test:live` with MERIDIAN_LIVE_TESTS=1 (see the file).
    exclude: process.env.MERIDIAN_LIVE_TESTS === "1" ? [] : ["src/test/live-integration.test.ts"],
    cache: false,
  },
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
      "server-only": path.resolve(__dirname, "./src/test/server-only-stub.ts"),
    },
  },
});
