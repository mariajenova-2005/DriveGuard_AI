import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// In dev the API/WebSocket run on :8000; the proxy keeps the browser same-origin.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://localhost:8000',
      '/ws': { target: 'ws://localhost:8000', ws: true },
    },
  },
})
