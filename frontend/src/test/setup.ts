import { beforeEach } from 'vitest'

// Тур уже пройден: тесты экранов не должны упираться в карусель; тесты тура сами чистят флаг
beforeEach(() => {
  localStorage.setItem('dm.tourSeen', '1')
})
