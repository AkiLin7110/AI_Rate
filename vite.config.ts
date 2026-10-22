import tailwindcss from '@tailwindcss/postcss';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';
import { fileURLToPath } from 'node:url';

export default defineConfig({
  plugins: [react()],
  css: { postcss: { plugins: [tailwindcss()] } },
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  cacheDir: './.cache/vite',
  server: {
    host: '127.0.0.1',
    port: 7110,
    strictPort: true,
    watch: {
      ignored: ['**/data/**', '**/integrations/**', '**/__pycache__/**'],
    },
  },
  build: { outDir: 'dist', emptyOutDir: true },
});
