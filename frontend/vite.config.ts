import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'
import { VitePWA } from 'vite-plugin-pwa'

const DEFAULT_BACKEND_URL = 'http://127.0.0.1:8000'
const BRAND_COLOR = '#1f3a5f'

export default defineConfig(({ mode }) => {
  // .env лежит в корне репозитория, рядом с backend/ и frontend/
  const env = loadEnv(mode, '..', '')

  return {
    plugins: [
      react(),
      VitePWA({
        // Новая сборка подхватывается при следующем открытии без ручной очистки кэша
        registerType: 'autoUpdate',
        includeAssets: ['favicon.ico', 'logo.png', 'logo-wide.png', 'apple-touch-icon-180x180.png'],
        manifest: {
          name: 'Цифровой механик',
          short_name: 'ЦМ',
          lang: 'ru',
          start_url: '/',
          display: 'standalone',
          orientation: 'portrait',
          theme_color: BRAND_COLOR,
          background_color: '#ffffff',
          icons: [
            { src: 'pwa-64x64.png', sizes: '64x64', type: 'image/png' },
            { src: 'pwa-192x192.png', sizes: '192x192', type: 'image/png' },
            { src: 'pwa-512x512.png', sizes: '512x512', type: 'image/png' },
            {
              src: 'maskable-icon-512x512.png',
              sizes: '512x512',
              type: 'image/png',
              purpose: 'maskable',
            },
          ],
        },
        workbox: {
          // Кэшируется только оболочка; /api всегда идёт в сеть
          globPatterns: ['**/*.{js,css,html,ico,png,svg}'],
          navigateFallback: '/index.html',
          navigateFallbackDenylist: [/^\/api\//],
          cleanupOutdatedCaches: true,
        },
        devOptions: { enabled: false },
      }),
    ],
    server: {
      host: '0.0.0.0',
      port: 5173,
      strictPort: true,
      proxy: {
        '/api': env.BACKEND_URL || DEFAULT_BACKEND_URL,
      },
    },
    preview: {
      host: '0.0.0.0',
      port: 4173,
      strictPort: true,
      proxy: {
        '/api': env.BACKEND_URL || DEFAULT_BACKEND_URL,
      },
    },
    test: {
      environment: 'jsdom',
      setupFiles: ['src/test/setup.ts'],
    },
  }
})
