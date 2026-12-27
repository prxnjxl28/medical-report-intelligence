import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Dev: Vite :5173, API proxied to FastAPI (or zero-dep server.py) :8000.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { '/api': 'http://localhost:8000' },
  },
})
