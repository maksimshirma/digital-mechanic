import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'
import ru from './locales/ru.json'

// Все строки интерфейса — в src/locales/<язык>.json; язык меняется без правки компонентов
void i18n.use(initReactI18next).init({
  resources: { ru: { translation: ru } },
  lng: 'ru',
  fallbackLng: 'ru',
  interpolation: { escapeValue: false },
  // Нет ключа — показываем сам ключ, в dev предупреждаем в консоли
  saveMissing: import.meta.env.DEV,
  missingKeyHandler: (_lngs, _ns, key) => {
    console.warn(`[i18n] нет ключа: ${key}`)
  },
})

export default i18n
