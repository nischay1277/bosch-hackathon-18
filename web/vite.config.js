import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Version B of the UI (look from the second team repo). /api goes to logpulse/api/web.py on port 8010.
export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: { "/api": process.env.API_URL || "http://127.0.0.1:8010" },
  },
});
