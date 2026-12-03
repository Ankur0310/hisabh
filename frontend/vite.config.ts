import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// Built into the Python package; the Python app serves it at /app on the laptop and the phone.
export default defineConfig({
  base: '/app/',
  plugins: [react(), tailwindcss()],
  build: {
    outDir: new URL('../src/pfos/web/spa', import.meta.url).pathname,
    emptyOutDir: true,
  },
  server: { proxy: { '/api': 'http://127.0.0.1:8000' } },
});
