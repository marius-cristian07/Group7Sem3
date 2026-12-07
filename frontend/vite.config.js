import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  // the dev server in docker passes api calls to the backend
  // so the browser sees one origin and cookies and csrf checks work
  server: {
    host: '0.0.0.0',
    allowedHosts: ['frontend'],
    port: 5173,
    strictPort: true,
    proxy: { '/api': { target: 'http://backend:8000', changeOrigin: false } },
  },
})
