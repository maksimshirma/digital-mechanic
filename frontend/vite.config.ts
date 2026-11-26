import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

const DEFAULT_BACKEND_URL = 'http://127.0.0.1:8000'

export default defineConfig(({ mode }) => {
  // .env лежит в корне репозитория, рядом с backend/ и frontend/
  const env = loadEnv(mode, '..', '')

  return {
    plugins: [react()],
    server: {
      host: '0.0.0.0',
      port: 5173,
      strictPort: true,
      proxy: {
        '/api': env.BACKEND_URL || DEFAULT_BACKEND_URL,
      },
    },
    test: {
      environment: 'jsdom',
    },
  }
})
