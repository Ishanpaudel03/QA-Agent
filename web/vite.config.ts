import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In development the UI runs on :5173 and forwards /api to the Python server on :8000,
// so both look like one site to the browser. `npm run build` writes web/dist, which
// `python -m qa_agent serve` serves directly; then only :8000 is needed.
export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: { "/api": { target: "http://127.0.0.1:8000" } },
  },
});
