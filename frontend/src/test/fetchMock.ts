import { vi } from 'vitest'

export type Route = {
  method?: string
  path: string | RegExp
  reply: (init: RequestInit, url: string) => Response | Promise<Response>
}

export function json(body: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(body === null ? null : JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', ...headers },
  })
}

export function empty(status = 204): Response {
  return new Response(null, { status })
}

// Подменяет fetch: первый подходящий маршрут отвечает; неизвестный путь — 404
export function mockApi(routes: Route[]) {
  const mock = vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = typeof input === 'string' ? input : input.toString()
    const method = (init.method ?? 'GET').toUpperCase()
    const route = routes.find(
      (candidate) =>
        (candidate.method ?? 'GET') === method &&
        (typeof candidate.path === 'string' ? url === candidate.path : candidate.path.test(url)),
    )
    if (!route) return json({ detail: `нет маршрута ${method} ${url}` }, 404)
    return route.reply(init, url)
  })
  vi.stubGlobal('fetch', mock)
  return mock
}

export function calls(mock: ReturnType<typeof mockApi>, method: string, path: string) {
  return mock.mock.calls.filter(
    ([url, init]) => url === path && ((init as RequestInit | undefined)?.method ?? 'GET') === method,
  )
}
