import { svelte } from '@sveltejs/vite-plugin-svelte';
import { defineConfig } from 'vitest/config';

const BACKEND_URL = process.env.MEDIAFORGE_BACKEND ?? 'http://127.0.0.1:8040';

export default defineConfig({
  plugins: [svelte()],
  server: {
    host: '127.0.0.1',
    port: 5213,
    strictPort: true,
    // In development the backend runs separately; in production FastAPI serves the build.
    proxy: { '/api': BACKEND_URL },
  },
  build: { outDir: '../src/mediaforge/server/dist', emptyOutDir: true },
  test: {
    environment: 'node',
    include: ['src/**/*.test.ts'],
  },
});
