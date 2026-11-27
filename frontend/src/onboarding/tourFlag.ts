// Тур пройден на этом устройстве; хранилище бывает недоступным (приватное окно) — тогда тур показывается при каждом входе
const KEY = 'dm.tourSeen'

export function tourSeen(): boolean {
  try {
    return localStorage.getItem(KEY) === '1'
  } catch {
    return false
  }
}

export function markTourSeen(): void {
  try {
    localStorage.setItem(KEY, '1')
  } catch {
    // Без хранилища тур просто покажется снова
  }
}
