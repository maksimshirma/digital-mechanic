import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import "../i18n.ts";
import ru from "../locales/ru.json";
import type { JournalEntry } from "./journal.ts";
import { JournalFeed } from "./JournalFeed.tsx";

const ENTRIES: JournalEntry[] = [
  {
    position: 1,
    kind: "step",
    model: "claude",
    tokens: { input: 10, output: 5, cached: 4 },
    thought: "Проверю ML",
    calls: [
      { name: "run_diagnostics", arguments: {}, observation: '{"ok":true}' },
    ],
    outcome: "tool_calls",
  },
  {
    position: 2,
    kind: "service",
    service: "ml",
    call: { name: "diagnose", arguments: { vehicle_id: "V1" } },
    observation: { status: "anomaly" },
    outcome: "ok",
  },
  {
    position: 3,
    kind: "alert",
    type: "repeat",
    text: "Повтор вызова",
    step: 1,
  },
];

function stubJournal(entries: JournalEntry[]) {
  const fetchMock = vi
    .fn()
    .mockResolvedValue(new Response(JSON.stringify(entries), { status: 200 }));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("loads the journal by session id and renders entries in order", async () => {
  const fetchMock = stubJournal(ENTRIES);

  render(<JournalFeed sessionId="DS-000001" />);

  expect(await screen.findByText(/Шаг 1/)).toBeTruthy();
  expect(fetchMock.mock.calls[0][0]).toBe("/api/sessions/DS-000001/journal");
  const items = screen.getAllByRole("listitem");
  expect(items).toHaveLength(3);
  expect(items[0].textContent).toContain("Проверю ML");
  expect(items[0].textContent).toContain("run_diagnostics");
  expect(items[1].textContent).toContain("ML: diagnose");
});

test("an alert is highlighted and shows its type, text and step", async () => {
  stubJournal(ENTRIES);

  render(<JournalFeed sessionId="DS-000001" />);

  const items = await screen.findAllByRole("listitem");
  const alert = items[2];
  expect(alert.className).toContain("journal__entry--alert");
  expect(alert.getAttribute("data-alert")).toBe("repeat");
  expect(alert.textContent).toContain(ru.journal.alert.repeat);
  expect(alert.textContent).toContain("Повтор вызова");
  expect(alert.textContent).toContain("к шагу 1");
  expect(items[0].className).not.toContain("journal__entry--alert");
});

test("empty journal shows the empty text", async () => {
  stubJournal([]);

  render(<JournalFeed sessionId="DS-000001" />);

  expect(await screen.findByText(ru.journal.empty)).toBeTruthy();
});

test("a failed load shows an error and retries on click", async () => {
  const fetchMock = vi
    .fn()
    .mockResolvedValueOnce(new Response("", { status: 500 }))
    .mockResolvedValueOnce(
      new Response(JSON.stringify(ENTRIES), { status: 200 }),
    );
  vi.stubGlobal("fetch", fetchMock);

  render(<JournalFeed sessionId="DS-000001" />);
  fireEvent.click(
    await screen.findByRole("button", { name: ru.journal.retry }),
  );

  expect(await screen.findByText(/Шаг 1/)).toBeTruthy();
  expect(fetchMock).toHaveBeenCalledTimes(2);
});
