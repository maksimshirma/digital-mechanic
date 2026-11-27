import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import '../i18n.ts'
import ru from '../locales/ru.json'
import { calls, json, mockApi, type Route } from '../test/fetchMock.ts'
import type { LibraryDocument } from './libraryApi.ts'
import { POLL_MS } from './libraryApi.ts'
import { LibrarySection } from './LibrarySection.tsx'

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

const doc = (id: string, title: string, extra: Partial<LibraryDocument> = {}): LibraryDocument => ({
  id,
  title,
  engine_models: ['ЯМЗ-236М2'],
  pages: 120,
  status: 'ready',
  archived: false,
  is_starter: false,
  ...extra,
})

const vehiclesRoute: Route = {
  path: '/api/vehicles',
  reply: () => json([{ vehicle_id: 'V1', garage_no: 'Г-1', make: 'МАЗ', model: null, engine_model: 'ЯМЗ-236М2' }]),
}

function library(documents: LibraryDocument[], extra: Route[] = []) {
  const state = { documents }
  const mock = mockApi([
    ...extra,
    { path: '/api/library/documents', reply: () => json(state.documents) },
    {
      method: 'POST',
      path: /\/api\/library\/documents\/[^/]+\/archive$/,
      reply: (_, url) => {
        const id = url.split('/')[4]
        state.documents = state.documents.map((item) => (item.id === id ? { ...item, archived: true } : item))
        return new Response(null, { status: 204 })
      },
    },
    {
      method: 'POST',
      path: /\/api\/library\/documents\/[^/]+\/restore$/,
      reply: (_, url) => {
        const id = url.split('/')[4]
        state.documents = state.documents.map((item) => (item.id === id ? { ...item, archived: false } : item))
        return new Response(null, { status: 204 })
      },
    },
    vehiclesRoute,
  ])
  return { state, mock }
}

async function fillAndSubmit(title = 'Manual A') {
  fireEvent.change(screen.getByLabelText(ru.chief.library.file), {
    target: { files: [new File(['%PDF-'], 'a.pdf', { type: 'application/pdf' })] },
  })
  fireEvent.change(screen.getByLabelText(ru.chief.library.title), { target: { value: title } })
  fireEvent.mouseDown(screen.getByRole('combobox', { name: ru.chief.library.engines }))
  fireEvent.click(await screen.findByRole('option', { name: 'ЯМЗ-236М2' }))
  fireEvent.keyDown(screen.getByRole('listbox'), { key: 'Escape' })
  await waitFor(() => expect(screen.queryByRole('listbox')).toBeNull())
  fireEvent.click(screen.getByRole('button', { name: ru.chief.library.submit }))
}

test('active documents show title, engines, pages and status; the archive is a separate list', async () => {
  library([doc('a', 'Manual A'), doc('b', 'Old manual', { archived: true, status: 'ready' })])

  render(<LibrarySection />)

  const row = (await screen.findByText('Manual A')).closest('li') as HTMLElement
  expect(within(row).getByText(/ЯМЗ-236М2/)).toBeTruthy()
  expect(within(row).getByText(/120/)).toBeTruthy()
  expect(within(row).getByText(ru.chief.library.status.ready)).toBeTruthy()
  expect(screen.queryByText('Old manual')).toBeNull()

  fireEvent.click(screen.getByRole('tab', { name: ru.chief.library.archiveList }))

  expect(await screen.findByText('Old manual')).toBeTruthy()
  expect(screen.queryByText('Manual A')).toBeNull()
})

test('archiving removes the document from the active list; the archive can return it', async () => {
  const { mock } = library([doc('a', 'Manual A')])

  render(<LibrarySection />)
  fireEvent.click(await screen.findByRole('button', { name: ru.chief.library.archive }))
  await waitFor(() => expect(screen.queryByText('Manual A')).toBeNull())
  expect(calls(mock, 'POST', '/api/library/documents/a/archive')).toHaveLength(1)

  fireEvent.click(screen.getByRole('tab', { name: ru.chief.library.archiveList }))
  fireEvent.click(await screen.findByRole('button', { name: ru.chief.library.restore }))
  await waitFor(() => expect(screen.queryByText('Manual A')).toBeNull())
  fireEvent.click(screen.getByRole('tab', { name: ru.chief.library.active }))

  expect(await screen.findByText('Manual A')).toBeTruthy()
  expect(calls(mock, 'POST', '/api/library/documents/a/restore')).toHaveLength(1)
})

test('there is no permanent delete on the screen', async () => {
  library([doc('a', 'Manual A')])

  render(<LibrarySection />)
  await screen.findByText('Manual A')

  expect(screen.queryByRole('button', { name: /удалить/i })).toBeNull()
})

test('an upload shows processing until ready, then the document is in the list', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  let uploadStatus = 'processing'
  const { state, mock } = library([], [
    {
      method: 'POST',
      path: '/api/library/documents',
      reply: () => json({ id: 'u1', status: 'processing' }, 202),
    },
    { path: '/api/library/uploads/u1', reply: () => json({ id: 'u1', status: uploadStatus, reason: null }) },
  ])

  render(<LibrarySection />)
  await screen.findByText(ru.chief.library.empty)
  await fillAndSubmit()

  expect(await screen.findByText(/Manual A.*обрабатывается/)).toBeTruthy()
  const post = calls(mock, 'POST', '/api/library/documents')[0][1] as RequestInit
  const form = post.body as FormData
  expect(form.get('title')).toBe('Manual A')
  expect(form.getAll('engine_models')).toEqual(['ЯМЗ-236М2'])
  expect((form.get('file') as File).name).toBe('a.pdf')

  uploadStatus = 'ready'
  state.documents = [doc('u1', 'Manual A')]
  await act(async () => {
    await vi.advanceTimersByTimeAsync(POLL_MS)
  })

  expect(await screen.findByText(ru.chief.library.status.ready)).toBeTruthy()
  expect(screen.queryByText(/обрабатывается/)).toBeNull()
})

test('a failed indexing shows the error with the reason', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  library([], [
    { method: 'POST', path: '/api/library/documents', reply: () => json({ id: 'u1', status: 'processing' }, 202) },
    {
      path: '/api/library/uploads/u1',
      reply: () => json({ id: 'u1', status: 'failed', reason: 'В PDF нет текстового слоя' }),
    },
  ])

  render(<LibrarySection />)
  await screen.findByText(ru.chief.library.empty)
  await fillAndSubmit()
  await screen.findByText(/обрабатывается/)
  await act(async () => {
    await vi.advanceTimersByTimeAsync(POLL_MS)
  })

  expect(await screen.findByText(/ошибка\. В PDF нет текстового слоя/)).toBeTruthy()
})

test('a rejected upload shows the server message', async () => {
  library([], [
    {
      method: 'POST',
      path: '/api/library/documents',
      reply: () => json({ detail: 'Документ «Manual A» уже есть в библиотеке' }, 409),
    },
  ])

  render(<LibrarySection />)
  await screen.findByText(ru.chief.library.empty)
  await fillAndSubmit()

  expect(await screen.findByText(/уже есть в библиотеке/)).toBeTruthy()
})

test('the submit button waits for file, title and engine models', async () => {
  library([])

  render(<LibrarySection />)
  await screen.findByText(ru.chief.library.empty)

  expect((screen.getByRole('button', { name: ru.chief.library.submit }) as HTMLButtonElement).disabled).toBe(true)
})
