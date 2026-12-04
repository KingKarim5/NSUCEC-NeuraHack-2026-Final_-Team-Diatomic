import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// Dev: `npm run dev` on :5173 proxies the API on :8000 (same-origin writes, so the backend's
// cross-origin guard is satisfied). Build: `npm run build` -> dist/, served by the backend at "/".
const API = process.env.API_TARGET || "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      "/api": { target: API, changeOrigin: true, headers: { origin: API } },
      "/health": { target: API, changeOrigin: true },
    },
  },
  build: { chunkSizeWarningLimit: 1600 },
});
