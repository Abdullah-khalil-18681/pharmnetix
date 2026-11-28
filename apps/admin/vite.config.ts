import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
  },
  server: {
    port: 5173,
    strictPort: true,
    // Same-origin API calls in dev, so the SameSite=Strict session cookie just works.
    proxy: { "/api": { target: "http://127.0.0.1:8000" } },
  },
  // Vendor code (React, motion, Radix, router) is ~260 kB gzipped; pages are split per route.
  // Served over the shop LAN, so this is fine; revisit if the store is hosted publicly.
  build: { chunkSizeWarningLimit: 900 },
  test: { environment: "node", include: ["src/**/*.test.ts"] },
});
