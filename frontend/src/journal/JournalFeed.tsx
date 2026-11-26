import { useTranslation } from "react-i18next";
import type {
  AlertEntry,
  JournalEntry,
  ServiceEntry,
  StepEntry,
} from "./journal.ts";
import "./JournalFeed.css";
import { useJournal } from "./useJournal.ts";

function pretty(value: unknown): string {
  return typeof value === "string" ? value : JSON.stringify(value, null, 2);
}

function StepItem({ entry }: { entry: StepEntry }) {
  const { t } = useTranslation();
  const { input, output, cached } = entry.tokens;
  return (
    <>
      <p className="journal__meta">
        {t("journal.step.title", { position: entry.position })} ·{" "}
        {entry.model ?? t("journal.noModel")} ·{" "}
        {t(`journal.outcome.${entry.outcome}`)}
      </p>
      <p className="journal__meta">
        {t("journal.tokens", { input, output, cached })}
      </p>
      {entry.thought && <p className="journal__text">{entry.thought}</p>}
      {entry.error && <p className="journal__error">{entry.error}</p>}
      {entry.calls.map((call, index) => (
        <details key={index} className="journal__call">
          <summary>{call.name}</summary>
          <pre>{pretty(call.arguments)}</pre>
          {call.observation !== null && <pre>{call.observation}</pre>}
        </details>
      ))}
    </>
  );
}

function ServiceItem({ entry }: { entry: ServiceEntry }) {
  const { t } = useTranslation();
  return (
    <>
      <p className="journal__meta">
        {t("journal.service.title", {
          service: entry.service.toUpperCase(),
          name: entry.call.name,
        })}{" "}
        · {t(`journal.serviceOutcome.${entry.outcome}`)}
      </p>
      <details className="journal__call">
        <summary>{t("journal.service.details")}</summary>
        <pre>{pretty(entry.call.arguments)}</pre>
        <pre>{pretty(entry.observation)}</pre>
      </details>
    </>
  );
}

function AlertItem({ entry }: { entry: AlertEntry }) {
  const { t } = useTranslation();
  return (
    <>
      <p className="journal__meta">
        {t(`journal.alert.${entry.type}`)}
        {entry.step !== null &&
          ` · ${t("journal.alert.step", { step: entry.step })}`}
      </p>
      <p className="journal__text">{entry.text}</p>
    </>
  );
}

function Item({ entry }: { entry: JournalEntry }) {
  if (entry.kind === "step") return <StepItem entry={entry} />;
  if (entry.kind === "service") return <ServiceItem entry={entry} />;
  return <AlertItem entry={entry} />;
}

// Лента шагов сессии: шаги агента, вызовы ML и ТОиР, тревоги (подсвечены)
export function JournalFeed({ sessionId }: { sessionId: string }) {
  const { t } = useTranslation();
  const { state, retry } = useJournal(sessionId);

  if (state.status === "loading")
    return <p role="status">{t("journal.loading")}</p>;
  if (state.status === "error") {
    return (
      <div>
        <p role="status">{t("journal.error")}</p>
        <button type="button" className="journal__retry" onClick={retry}>
          {t("journal.retry")}
        </button>
      </div>
    );
  }
  if (state.entries.length === 0) return <p>{t("journal.empty")}</p>;
  return (
    <ol className="journal">
      {state.entries.map((entry) => (
        <li
          key={entry.position}
          className={`journal__entry journal__entry--${entry.kind}`}
          data-alert={entry.kind === "alert" ? entry.type : undefined}
        >
          <Item entry={entry} />
        </li>
      ))}
    </ol>
  );
}
