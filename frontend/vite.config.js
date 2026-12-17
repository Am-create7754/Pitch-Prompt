import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  // GitHub Pages serves the static demo under /<repo>/ (see scripts/build_demo.sh).
  base: process.env.VITE_BASE || '/',
  plugins: [react()],
  server: {
    // Dev-only proxy so the browser only ever talks to same-origin `/api/*` --
    // the FastAPI backend runs on :8000, never exposed directly to the page's own
    // origin logic. See docs/ARCHITECTURE.md "Phase 11".
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: './src/setupTests.js',
    // Vitest's default "forks" pool times out trying to spawn worker processes in
    // some sandboxed/CI environments (confirmed in this project's own dev
    // container) -- "threads" works reliably everywhere and has no real downside
    // for this project's test suite size.
    pool: 'threads',
  },
})
