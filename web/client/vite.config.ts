import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The API is the FastAPI app in web/api, run separately:
//   python -m uvicorn web.api.main:app --port 8000
// Proxying /api keeps the client same-origin in development, so nothing in the
// client ever hard-codes a host, the production build is served beside the
// API and uses the same relative paths.
const API = process.env.CNA_API ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true,
    proxy: { "/api": { target: API, changeOrigin: false } },
  },
  preview: {
    port: 4173,
    proxy: { "/api": { target: API, changeOrigin: false } },
  },
  build: { outDir: "dist", sourcemap: true },
});
