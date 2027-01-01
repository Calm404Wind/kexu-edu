import { defineConfig } from 'vite';
import vue from '@vitejs/plugin-vue';

export default defineConfig({
  plugins: [vue()],
  server: { host: '127.0.0.1', port: 5179, strictPort: true, proxy: { '/api': 'http://127.0.0.1:8790' } },
  build: {
    // Keep styles available before the first view mounts, including when many
    // preview workstations open different lazy-loaded views at the same time.
    cssCodeSplit: process.env.VITE_PORTAL_PREVIEW !== '1',
    rollupOptions: {
      output: {
        manualChunks(id) {
          const path = id.replaceAll('\\', '/');
          if (path.includes('/node_modules/lucide-vue-next/')) return 'vendor-lucide';
          if (path.includes('/node_modules/zrender/')) return 'vendor-zrender';
          if (path.includes('/node_modules/echarts/')) return 'vendor-echarts';
        },
      },
    },
  },
});
