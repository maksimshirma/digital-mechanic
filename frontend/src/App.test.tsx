import { render } from '@testing-library/react'
import { expect, test } from 'vitest'
import App from './App.tsx'

test('App renders', () => {
  const { container } = render(<App />)

  expect(container.querySelector('main')).not.toBeNull()
})
