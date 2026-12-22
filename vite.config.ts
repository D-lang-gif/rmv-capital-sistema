/**
 * App web moderna (Grok Build, desarrollo local y preview).
 *   npm run dev      →  http://127.0.0.1:5173/
 *   npm run build    →  dist/
 * El build de GitHub Pages sigue en vite.pages.config.ts (base /rmv-capital-sistema/).
 */
import { resolve } from "node:path";
import { defineConfig } from "vite";
import viteReact from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

const RAIZ = import.meta.dirname;

export default defineConfig({
  root: RAIZ,
  base: "/",
  publicDir: resolve(RAIZ, "public"),
  envDir: RAIZ,
  resolve: { alias: { "@": resolve(RAIZ, "src") } },
  plugins: [tailwindcss(), viteReact()],
  build: {
    outDir: resolve(RAIZ, "dist"),
    emptyOutDir: true,
    sourcemap: false,
    chunkSizeWarningLimit: 1800,
  },
  server: { host: "127.0.0.1", port: 5173, strictPort: true },
  preview: { host: "127.0.0.1", port: 4173, strictPort: true },
});
