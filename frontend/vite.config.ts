import { defineConfig, type Plugin } from 'vite';
import vue from '@vitejs/plugin-vue';
import { fileURLToPath, URL } from 'node:url';

// MapLibre uses a module worker. Emit it in the app's Rollup graph so both
// threads can reuse one hashed copy of maplibre-gl-shared from the HTTP cache.
function mapLibreWorker(): Plugin {
  const worker = 'maplibre-gl/dist/maplibre-gl-worker.mjs';
  const id = '\0maplibre-worker-url';
  return {
    name: 'maplibre-module-worker',
    apply: 'build',
    enforce: 'pre',
    resolveId(source) {
      if (source === worker + '?worker&url') return id;
    },
    async load(source) {
      if (source !== id) return;
      const entry = await this.resolve(worker);
      if (!entry) this.error('MapLibre worker not found');
      const ref = this.emitFile({ type: 'chunk', id: entry.id });
      return `export default import.meta.ROLLUP_FILE_URL_${ref};`;
    },
  };
}

export default defineConfig({
  plugins: [vue(), mapLibreWorker()],
  envDir: '../',
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  optimizeDeps: {
    exclude: ['maplibre-gl'],
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id.endsWith('/maplibre-gl/dist/maplibre-gl.mjs')) return 'maplibre';
          if (id.endsWith('/maplibre-gl/dist/maplibre-gl-shared.mjs')) return 'maplibre-shared';
        },
      },
    },
  },
  server: {
    port: 5173,
    host: true,
  },
});
