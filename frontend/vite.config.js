import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
// Прокси для локальной разработки: Mini App обращается к бэкенду по /api
export default defineConfig({
    plugins: [react()],
    server: {
        port: 5173,
        host: true,
        proxy: {
            "/api": { target: "http://localhost:8000", changeOrigin: true },
            "/payments": { target: "http://localhost:8000", changeOrigin: true },
        },
    },
    build: { outDir: "dist", sourcemap: false },
});
