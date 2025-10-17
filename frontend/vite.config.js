import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://localhost:8080',
        changeOrigin: true,
        secure: false,
        // optional: rewrite paths if your backend uses /api1
        // rewrite: (path) => path.replace(/^\/api/, '/api1'),
      },
    },
  },
  preview: {
    port: 5173,
  },
})
