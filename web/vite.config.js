import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// While developing, /api calls go to the Python server. Change it with: API_URL=https://... npm run dev
const api = process.env.API_URL || "http://localhost:8000";

export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/api": { target: api, changeOrigin: true } } },
  build: { chunkSizeWarningLimit: 800 }, // three.js is big, but it loads after the page is ready
});
