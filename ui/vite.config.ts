import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  server: {
    port: 3030,
    proxy: {
      '/twin': 'http://127.0.0.1:8003',
      '/sim':  'http://127.0.0.1:8001',
      '/splunk': 'http://127.0.0.1:8002',
      '/napi/read':  'http://127.0.0.1:8004',
      '/napi/write': 'http://127.0.0.1:8007',
      '/agents':      'http://127.0.0.1:8006',
      '/discussions': 'http://127.0.0.1:8006',
      '/dashboard':   'http://127.0.0.1:8006',
      '/entity':      'http://127.0.0.1:8006',
      '/audit':      'http://127.0.0.1:8003',  // audit mounted on twin
      '/ep':         'http://127.0.0.1:8005',
    },
  },
});
