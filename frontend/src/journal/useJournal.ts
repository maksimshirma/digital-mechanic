import { useCallback, useEffect, useRef, useState } from "react";
import { fetchJournal, type JournalState } from "./journal.ts";

export function useJournal(sessionId: string): {
  state: JournalState;
  retry: () => void;
} {
  const [state, setState] = useState<JournalState>({ status: "loading" });
  const controllerRef = useRef<AbortController | null>(null);

  // Новый запрос отменяет предыдущий; результат отменённого игнорируется
  const start = useCallback(() => {
    controllerRef.current?.abort();
    const controller = new AbortController();
    controllerRef.current = controller;
    fetchJournal(sessionId, controller.signal).then(
      (entries) => {
        if (!controller.signal.aborted) setState({ status: "ok", entries });
      },
      () => {
        if (!controller.signal.aborted) setState({ status: "error" });
      },
    );
  }, [sessionId]);

  useEffect(() => {
    start();
    return () => controllerRef.current?.abort();
  }, [start]);

  const retry = useCallback(() => {
    setState({ status: "loading" });
    start();
  }, [start]);

  return { state, retry };
}
