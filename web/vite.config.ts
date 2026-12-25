import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  // While developing, calls to /api go to the Python server.
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
});
