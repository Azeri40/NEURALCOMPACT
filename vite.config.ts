import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

export default defineConfig({
  // GitHub Pages serves the site from /<repo>/; the deploy workflow sets VITE_BASE.
  base: process.env.VITE_BASE ?? '/',
  plugins: [react(), tailwindcss()],
  server: {
    port: 3000,
    strictPort: true,
    host: '127.0.0.1',
    // Forward API calls to the Java API gateway (backend/gateway, port 8080).
    proxy: {
      '/api': { target: process.env.VITE_GATEWAY ?? 'http://127.0.0.1:8080', changeOrigin: true },
    },
  },
  build: {
    // three.js is ~1 MB minified on its own; it is lazy-loaded, so the warning is expected.
    chunkSizeWarningLimit: 1100,
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (!id.includes('node_modules')) return;
          if (/[\/](recharts|d3-|victory-vendor|lodash)/.test(id)) return 'charts';
          if (/[\/](katex|react-markdown|remark-|rehype-|micromark|mdast-|hast-|unified|highlight\.js|lowlight)/.test(id)) return 'markdown';
          if (/[\/](motion|framer-motion|motion-dom|motion-utils)[\/]/.test(id)) return 'motion';
          if (/[\/](react|react-dom|react-router|react-router-dom|scheduler)[\/]/.test(id)) return 'react';
        },
      },
    },
  },
});
