import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [
    react(),
    {
      name: 'exclude-local-preview',
      apply: 'build',
      transformIndexHtml: {
        order: 'pre',
        handler: html => html.replace(/<!-- impeccable-live-start -->[\s\S]*?<!-- impeccable-live-end -->/g, ''),
      },
    },
  ],
  server: {
    // in development, /api/... is forwarded to the FastAPI server (run it with uvicorn on port 8000)
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        rewrite: path => path.replace(/^\/api/, ''),
      },
    },
  },
})
