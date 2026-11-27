import { describe, expect, it } from 'vitest'
import { theme } from './theme.ts'

describe('theme', () => {
  it('фон и карточки приглушённые, не чисто белые', () => {
    expect(theme.palette.background.default).toBe('#ebe8e1')
    expect(theme.palette.background.paper).toBe('#f6f4ef')
    expect(theme.palette.primary.main).toBe('#1f3a5f')
    for (const color of [theme.palette.background.default, theme.palette.background.paper]) {
      expect(color.toLowerCase()).not.toMatch(/^#f{3}(f{3})?$/)
    }
  })
})
