import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
// Dev server proxies /api to the FastAPI backend so the refresh cookie is same-origin.
export default defineConfig({
    plugins: [react(), tailwindcss()],
    server: {
        port: 5173,
        proxy: { "/api": { target: "http://localhost:8000", changeOrigin: false } },
    },
});
