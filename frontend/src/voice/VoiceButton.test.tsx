import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { useState } from 'react'
import { afterEach, expect, test, vi } from 'vitest'
import { ChatInput } from '../agent/ChatInput.tsx'
import '../i18n.ts'
import ru from '../locales/ru.json'
import { RecognitionError, type Recognizer } from './recognizer.ts'

afterEach(cleanup)

function fakeRecognizer(...phrases: (string | Error)[]): Recognizer {
  return {
    listen: vi.fn(async () => {
      const next = phrases.shift() ?? ''
      if (next instanceof Error) throw next
      return next
    }),
    stop: vi.fn(),
  }
}

function Input({ recognizer, onSend }: { recognizer: Recognizer | null; onSend: (text: string) => void }) {
  const [text, setText] = useState('')
  return <ChatInput disabled={false} text={text} onText={setText} onSend={onSend} recognizer={recognizer} />
}

function field() {
  return screen.getByLabelText(ru.chat.placeholder) as HTMLTextAreaElement
}

test('recognised text goes into the field for editing', async () => {
  const onSend = vi.fn()
  render(<Input recognizer={fakeRecognizer('Что проверить')} onSend={onSend} />)

  fireEvent.click(screen.getByRole('button', { name: ru.voice.start }))

  await vi.waitFor(() => expect(field().value).toBe('Что проверить'))
  expect(onSend).not.toHaveBeenCalled()
})

test('a phrase ending with "отправить" is sent without the word', async () => {
  const onSend = vi.fn()
  render(<Input recognizer={fakeRecognizer('Можно ехать своим ходом отправить')} onSend={onSend} />)

  fireEvent.click(screen.getByRole('button', { name: ru.voice.start }))

  await vi.waitFor(() => expect(onSend).toHaveBeenCalledWith('Можно ехать своим ходом', []))
  expect(field().value).toBe('')
})

test('voice adds to text already in the field', async () => {
  const onSend = vi.fn()
  render(<Input recognizer={fakeRecognizer('на базу отправить')} onSend={onSend} />)
  fireEvent.change(field(), { target: { value: 'Можно перегнать' } })

  fireEvent.click(screen.getByRole('button', { name: ru.voice.start }))

  await vi.waitFor(() => expect(onSend).toHaveBeenCalledWith('Можно перегнать на базу', []))
})

test('without Web Speech API the mic button is disabled with a hint', () => {
  render(<Input recognizer={null} onSend={vi.fn()} />)

  const mic = screen.getByRole('button', { name: ru.voice.unavailable }) as HTMLButtonElement
  expect(mic.disabled).toBe(true)
})

test('denied microphone disables the button with the hint', async () => {
  render(<Input recognizer={fakeRecognizer(new RecognitionError('not-allowed'))} onSend={vi.fn()} />)

  fireEvent.click(screen.getByRole('button', { name: ru.voice.start }))

  const mic = (await screen.findByRole('button', { name: ru.voice.unavailable })) as HTMLButtonElement
  expect(mic.disabled).toBe(true)
  expect(field().disabled).toBe(false)
})
