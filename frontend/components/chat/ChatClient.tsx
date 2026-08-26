"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { type Messages, makeTranslate } from "../../lib/i18n";
import { readFrames } from "../../lib/sse";
import { Panel } from "../ui/Panel";
import { type ChatAnswer, AnswerPanel } from "./AnswerPanel";
import { type TurnProgress, ProgressTrail } from "./ProgressTrail";

/**
 * The chat surface, and the recovery logic that makes a dropped connection cheap.
 *
 * ```
 * idle -> posting -> streaming --answer|error--> answered | withheld | failed
 *                       |
 *              the stream ends with no terminal frame
 *                       v
 *              recovering: poll the run by id until it settles
 * ```
 *
 * Three things here are not incidental.
 *
 * **The run id is stashed the instant it arrives.** It comes only in the first
 * progress event, and everything downstream -- reload recovery, the 429 branch --
 * needs it. A stream that dies before that event is genuinely unrecoverable: there
 * is no endpoint that lists runs, and inventing one would be an audit surface
 * rather than a fix. So that case says so instead of guessing.
 *
 * **429 is the ordinary case, not a fault.** The API runs one turn at a time, so a
 * reconnect while the old turn is still going gets refused. Retrying automatically
 * would charge for the same answer twice, so the offer is to read the run that is
 * already running.
 *
 * **Nothing is ever re-asked automatically.** Every path out of a broken stream
 * reads by id.
 */

type Phase =
  | "idle"
  | "posting"
  | "streaming"
  | "settled"
  | "recovering"
  | "unrecoverable"
  | "busy"
  | "unavailable";

const RUN_KEY = "fin-assist.chat.run_id";
const POLL_INTERVAL_MS = 2000;
// The chat wall-clock budget is 45s, so a minute of polling covers a turn that
// ran to its limit and stopped. Past that, something else is wrong and saying so
// beats polling forever.
const POLL_ATTEMPTS = 30;

export function ChatClient({ messages }: { messages: Messages }) {
  const t = makeTranslate(messages);

  const [phase, setPhase] = useState<Phase>("idle");
  const [question, setQuestion] = useState("");
  const [events, setEvents] = useState<TurnProgress[]>([]);
  const [answer, setAnswer] = useState<ChatAnswer | null>(null);
  const [detail, setDetail] = useState<string | null>(null);
  // A string, not a number. The client only ever puts this in a URL or on screen,
  // and parsing it would be reaching around the money rules for no reason --
  // `window.parseInt` dodges the lint rule rather than the reasoning behind it.
  //
  // State rather than a ref because the panel header renders it. The async path in
  // `ask` uses a local instead of reading this back, which is the honest fix for a
  // stale closure: there is one value, and the code that needs it after an await
  // already has it in hand.
  const [runId, setRunId] = useState<string | null>(null);
  // The thread the next question continues, or null to start one.
  //
  // **React state and deliberately not `sessionStorage`.** A reload starts a new
  // conversation, which is a real limitation and the honest one to ship with: the
  // page renders one answer at a time, so a thread that survived a reload would be
  // a memory the reader cannot see. `page-ask.md`'s card stack is what makes a
  // persisted thread legible, and it persists the two together.
  //
  // A string for `runId`'s reason -- this only ever goes into a request body or on
  // screen, and parsing it would reach around the money rules for nothing.
  const [threadId, setThreadId] = useState<string | null>(null);
  const resumed = useRef(false);

  const fetchRun = useCallback(async (id: string): Promise<ChatAnswer | null> => {
    const response = await fetch(`/api/chat/runs/${id}`, { cache: "no-store" });
    if (!response.ok) return null;
    return (await response.json()) as ChatAnswer;
  }, []);

  const settle = useCallback((next: ChatAnswer) => {
    setAnswer(next);
    setPhase("settled");
    if (next.status !== "running") window.sessionStorage.removeItem(RUN_KEY);
  }, []);

  const recover = useCallback(
    async (id: string) => {
      // Also the place the id becomes visible, so the resume-on-mount effect has
      // no state update of its own to make.
      setRunId(id);
      setPhase("recovering");
      for (let attempt = 0; attempt < POLL_ATTEMPTS; attempt += 1) {
        const found = await fetchRun(id);
        if (found !== null && found.status !== "running") {
          settle(found);
          return;
        }
        await new Promise((resolve) => window.setTimeout(resolve, POLL_INTERVAL_MS));
      }
      setPhase("unrecoverable");
    },
    [fetchRun, settle],
  );

  // A reload during a turn lands here. The id outlives the page, so the answer is
  // still reachable -- which is the entire reason the backend commits the run row
  // before the id leaves the process.
  //
  // The first read happens before any state update, deliberately: a settled run is
  // rendered from one request instead of entering the polling loop to discover it
  // was already finished, and an effect that updates state synchronously on mount
  // is a double render React now warns about.
  useEffect(() => {
    if (resumed.current) return;
    resumed.current = true;
    const stashed = window.sessionStorage.getItem(RUN_KEY);
    if (stashed === null || !/^\d+$/.test(stashed)) return;

    void (async () => {
      const found = await fetchRun(stashed);
      if (found === null) {
        // The run is gone or was never ours. Say nothing rather than resurrect a
        // stale id on every page load.
        window.sessionStorage.removeItem(RUN_KEY);
        return;
      }
      if (found.status === "running") await recover(stashed);
      else {
        setRunId(stashed);
        settle(found);
      }
    })();
  }, [fetchRun, recover, settle]);

  async function ask(text: string) {
    const trimmed = text.trim();
    if (trimmed === "" || phase === "posting" || phase === "streaming") return;

    setPhase("posting");
    setEvents([]);
    setAnswer(null);
    setDetail(null);
    setRunId(null);
    window.sessionStorage.removeItem(RUN_KEY);
    // The ids this call learns, kept locally: after an await, component state is
    // whatever it was when the closure was made.
    let seen: string | null = null;
    // Read before the request rather than after, for the same reason: the state
    // setter below runs long after this closure was made.
    const continuing = threadId;

    let response: Response;
    try {
      response = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(
          continuing === null
            ? { question: trimmed }
            : { question: trimmed, conversation_id: continuing },
        ),
      });
    } catch {
      setPhase("unavailable");
      setDetail(t("chat.unavailable"));
      return;
    }

    if (response.status === 429) {
      setPhase("busy");
      setDetail(t("chat.busy"));
      return;
    }
    // The thread cannot take another turn: it is full, or the build moved under it,
    // or it is gone. The next question has to start a new one, so the id is dropped
    // **here** rather than left for the reader to work around -- a second press with
    // the same id would get the same refusal, which reads as a broken button.
    //
    // Not `unavailable`: nothing is wrong with the API and pressing again works.
    if (response.status === 404 || response.status === 409) {
      setThreadId(null);
      setPhase("idle");
      setDetail(t("chat.thread_ended"));
      return;
    }
    if (!response.ok || response.body === null) {
      setPhase("unavailable");
      setDetail(await problemDetail(response, t("chat.unavailable")));
      return;
    }

    setPhase("streaming");
    let terminal = false;
    try {
      for await (const frame of readFrames(response.body)) {
        if (frame.event === "progress") {
          const event = JSON.parse(frame.data) as TurnProgress;
          setEvents((current) => [...current, event]);
          if (event.kind === "run_started" && event.run_id !== null) {
            seen = String(event.run_id);
            setRunId(seen);
            window.sessionStorage.setItem(RUN_KEY, seen);
          }
          // Off whichever frame carries it, and set unconditionally rather than
          // only when it is currently null: on turn one this is how the thread is
          // learned at all, and on later turns it is the same value again.
          if (event.conversation_id !== null && event.conversation_id !== undefined) {
            setThreadId(String(event.conversation_id));
          }
        } else if (frame.event === "answer" || frame.event === "error") {
          terminal = true;
          settle(JSON.parse(frame.data) as ChatAnswer);
        }
      }
    } catch {
      // A broken stream, which is not a broken turn.
    }

    if (!terminal) {
      const id = seen;
      if (id === null) {
        setPhase("unrecoverable");
        setDetail(t("chat.unrecoverable"));
      } else {
        setDetail(t("chat.recovering"));
        await recover(id);
      }
    }
  }

  const busy = phase === "posting" || phase === "streaming" || phase === "recovering";

  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <Panel title={t("chat.heading")}>
        <form
          className="space-y-2"
          onSubmit={(submit) => {
            submit.preventDefault();
            void ask(question);
          }}
        >
          <div className="flex gap-2">
            <input
              className="flex-1 border border-border bg-transparent px-2 py-1 text-sm outline-none focus:border-fg-interactive"
              placeholder={t("chat.placeholder")}
              value={question}
              onChange={(change) => setQuestion(change.target.value)}
              maxLength={2000}
              disabled={busy}
            />
            <button
              className="border-rule label hover:text-fg border px-3 disabled:opacity-50"
              type="submit"
              disabled={busy}
            >
              {busy ? t("chat.sending") : t("chat.send")}
            </button>
          </div>
          <div className="flex flex-wrap gap-2">
            {["chat.preset.quote", "chat.preset.reference", "chat.preset.alerts"].map((key) => (
              <button
                key={key}
                type="button"
                className="border-border text-fg-muted hover:text-fg border px-2 py-0.5 text-xs disabled:opacity-50"
                disabled={busy}
                onClick={() => {
                  setQuestion(t(key));
                  void ask(t(key));
                }}
              >
                {t(key)}
              </button>
            ))}
          </div>
        </form>
      </Panel>

      {events.length > 0 || detail !== null || answer !== null ? (
        <Panel
          title={t("nav.chat")}
          meta={runId !== null ? `${t("chat.footer.run")} ${runId}` : undefined}
        >
          <div className="space-y-3">
            {/* `settled` rather than letting the trail infer it: the last event before
                an answer is `verifying`, so a turn stuck there is indistinguishable from
                one that finished. The phase is the only thing that knows. */}
            <ProgressTrail events={events} settled={phase === "settled"} t={t} />
            {detail !== null && answer === null ? (
              <p className="text-fg-muted text-sm">{detail}</p>
            ) : null}
            {phase === "busy" && runId !== null ? (
              <button
                type="button"
                className="border-border label hover:text-fg border px-2 py-0.5"
                onClick={() => void recover(runId)}
              >
                {t("chat.busy.recover")}
              </button>
            ) : null}
            {answer !== null ? <AnswerPanel answer={answer} t={t} /> : null}
          </div>
        </Panel>
      ) : null}
    </div>
  );
}

async function problemDetail(response: Response, fallback: string): Promise<string> {
  try {
    const body: unknown = await response.json();
    if (body && typeof body === "object" && "detail" in body) {
      return String((body as { detail: unknown }).detail);
    }
  } catch {
    /* fall through */
  }
  return fallback;
}
