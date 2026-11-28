import { defineConfig, minimal2023Preset } from '@vite-pwa/assets-generator/config'

// Белый: чёрно-красная линия логотипа на фирменном синем не читается
const ICON_BACKGROUND = '#ffffff'

// Иконки PWA из одного исходника: заменить public/logo.png и выполнить npm run icons
export default defineConfig({
  preset: {
    ...minimal2023Preset,
    maskable: {
      ...minimal2023Preset.maskable,
      resizeOptions: { background: ICON_BACKGROUND },
    },
    apple: {
      ...minimal2023Preset.apple,
      resizeOptions: { background: ICON_BACKGROUND },
    },
  },
  images: ['public/logo.png'],
})
