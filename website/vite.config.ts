import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  // Render serves the site from the root of its own address.
  base: "/",
  plugins: [react()],
  // The same address every time, reachable as both localhost and 127.0.0.1.
  server: { host: "127.0.0.1", port: 5173, strictPort: true },
  test: { environment: "jsdom" },
});
