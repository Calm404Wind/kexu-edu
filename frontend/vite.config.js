import { defineConfig } from 'vite';
import vue from '@vitejs/plugin-vue';

export default defineConfig({
  plugins: [vue()],
  server: { host: '127.0.0.1', port: 5179, strictPort: true, proxy: { '/api': 'http://127.0.0.1:8790' } },
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          const path = id.replaceAll('\\', '/');
          if (path.includes('/node_modules/lucide-vue-next/')) return 'vendor-lucide';
          if (/\/node_modules\/(echarts|zrender)\//.test(path)) return 'vendor-echarts';
        },
      },
    },
  },
});
