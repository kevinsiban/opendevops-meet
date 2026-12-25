import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// En développement (npm run dev), l'API et LiveKit sont joints via le proxy de Vite.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://127.0.0.1:8000',
      '/rtc': { target: 'ws://127.0.0.1:7880', ws: true },
    },
  },
});
