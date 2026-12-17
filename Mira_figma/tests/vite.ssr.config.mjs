// Minimal build config for the ending tests: compiles EndingCinematic.tsx for Node (no Figma plugins).
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  publicDir: false, // no need to copy the art for a render test
  logLevel: "warn",
  build: { ssr: "src/EndingCinematic.tsx", outDir: "tests/.build", emptyOutDir: true, minify: false },
});
