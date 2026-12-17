// Minimal build config for the frontend tests: compiles the tested modules for Node (no Figma plugins).
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  publicDir: false, // no need to copy the art for a render test
  logLevel: "warn",
  build: {
    ssr: true, outDir: "tests/.build", emptyOutDir: true, minify: false,
    rollupOptions: { input: { EndingCinematic: "src/EndingCinematic.tsx", audio: "src/audio.ts", voice: "src/voice.ts" } },
  },
});
