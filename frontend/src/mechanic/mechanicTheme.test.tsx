import { Button, IconButton, List, ListItemButton, ThemeProvider } from '@mui/material'
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { theme } from '../theme.ts'
import { mechanicTheme } from './mechanicTheme.ts'

function renderWith(provided: typeof theme) {
  render(
    <ThemeProvider theme={provided}>
      <Button variant="contained" size="large">
        Главная
      </Button>
      <Button size="small">Малая</Button>
      <IconButton aria-label="иконка">i</IconButton>
      <List>
        <ListItemButton>Строка</ListItemButton>
      </List>
    </ThemeProvider>,
  )
}

afterEach(cleanup)

const style = (element: HTMLElement) => getComputedStyle(element)

describe('mechanicTheme', () => {
  it('главная кнопка во всю ширину и не ниже 56 px, любая кнопка не ниже 48 px', () => {
    renderWith(mechanicTheme)
    expect(style(screen.getByRole('button', { name: 'Главная' })).width).toBe('100%')
    expect(style(screen.getByRole('button', { name: 'Главная' })).minHeight).toBe('56px')
    expect(style(screen.getByRole('button', { name: 'Малая' })).minHeight).toBe('48px')
    expect(style(screen.getByRole('button', { name: 'иконка' })).minHeight).toBe('48px')
    expect(style(screen.getByRole('button', { name: 'иконка' })).minWidth).toBe('48px')
  })

  it('строки списка не ниже 56 px', () => {
    renderWith(mechanicTheme)
    expect(style(screen.getByRole('button', { name: 'Строка' })).minHeight).toBe('56px')
  })

  it('базовый шрифт 18 px', () => {
    expect(mechanicTheme.typography.body1.fontSize).toBe('1.125rem')
  })

  it('общая тема размеры не меняет', () => {
    renderWith(theme)
    expect(style(screen.getByRole('button', { name: 'Главная' })).width).not.toBe('100%')
    expect(style(screen.getByRole('button', { name: 'Малая' })).minHeight).not.toBe('48px')
  })
})
