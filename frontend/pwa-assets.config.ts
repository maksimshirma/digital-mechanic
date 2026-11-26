import { defineConfig, minimal2023Preset } from '@vite-pwa/assets-generator/config'

const BRAND_BACKGROUND = '#1f3a5f'

// Иконки PWA из одного исходника: заменить public/logo.svg и выполнить npm run icons
export default defineConfig({
  preset: {
    ...minimal2023Preset,
    maskable: {
      ...minimal2023Preset.maskable,
      resizeOptions: { background: BRAND_BACKGROUND },
    },
    apple: {
      ...minimal2023Preset.apple,
      resizeOptions: { background: BRAND_BACKGROUND },
    },
  },
  images: ['public/logo.svg'],
})
