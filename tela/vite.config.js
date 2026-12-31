import { defineConfig } from "vite";
import { svelte } from "@sveltejs/vite-plugin-svelte";

// A tela compilada vai para galeria/web, de onde o app a serve em /web/.
// No desenvolvimento ("npm run dev"), os pedidos /api vão para o app aberto na porta 8765.
export default defineConfig({
  plugins: [svelte()],
  base: "/web/",
  build: { outDir: "../galeria/web", emptyOutDir: true, assetsDir: "assets", chunkSizeWarningLimit: 800 },
  server: { proxy: { "/api": "http://127.0.0.1:8765" } },
});
