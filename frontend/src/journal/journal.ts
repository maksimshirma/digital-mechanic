export type StepOutcome = "answer" | "limit" | "error" | "tool_calls";
export type AlertType = "repeat" | "hook_denied" | "budget";

export interface ToolCall {
  name: string;
  arguments: unknown;
  observation: string | null;
}

export interface StepEntry {
  position: number;
  kind: "step";
  model: string | null;
  tokens: { input: number; output: number; cached: number };
  thought: string | null;
  calls: ToolCall[];
  outcome: StepOutcome;
  error?: string;
}

export interface ServiceEntry {
  position: number;
  kind: "service";
  service: string;
  call: { name: string; arguments: unknown };
  observation: unknown;
  outcome: "ok" | "error";
}

export interface AlertEntry {
  position: number;
  kind: "alert";
  type: AlertType;
  text: string;
  step: number | null;
}

export type JournalEntry = StepEntry | ServiceEntry | AlertEntry;

export type JournalState =
  | { status: "loading" }
  | { status: "error" }
  | { status: "ok"; entries: JournalEntry[] };

// Журнал по id сессии вида DS-000001: записи уже идут по порядку
export async function fetchJournal(
  sessionId: string,
  signal: AbortSignal,
): Promise<JournalEntry[]> {
  const response = await fetch(
    `/api/sessions/${encodeURIComponent(sessionId)}/journal`,
    { signal },
  );
  if (!response.ok) throw new Error(`journal ${response.status}`);
  return (await response.json()) as JournalEntry[];
}
