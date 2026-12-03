import type {
  ChangeEvent,
  FormEvent,
  RefObject,
} from "react";
import type {
  AgentResult,
  AgentToolCall,
} from "../lib/agent-contract";
import type {
  AgentChatState,
  AgentFailedTurn,
  AgentPendingTurn,
  AgentResolvedTurn,
  AgentUserTurn,
} from "../lib/agent-state";
import { canClear, hasPendingTurn } from "../lib/agent-state";

export const EXAMPLE_QUESTIONS = [
  {
    label: "OGDC price",
    question: "What's OGDC trading at right now?",
  },
  {
    label: "HBL fundamentals",
    question: "What is the P/E ratio for HBL?",
  },
  {
    label: "Cement sector",
    question: "How is the cement sector performing today?",
  },
  {
    label: "meezan bank",
    question: "quote for meezan bank",
  },
] as const;

interface AgentChatViewProps {
  state: AgentChatState;
  input?: string;
  logRef?: RefObject<HTMLDivElement | null>;
  inputRef?: RefObject<HTMLInputElement | null>;
  onChange?: (event: ChangeEvent<HTMLInputElement>) => void;
  onSubmit?: (event: FormEvent<HTMLFormElement>) => void;
  onClear?: () => void;
  onExample?: (question: string) => void;
}

export function AgentChatView({
  state,
  input = "",
  logRef,
  inputRef,
  onChange,
  onSubmit,
  onClear,
  onExample,
}: AgentChatViewProps) {
  const pending = hasPendingTurn(state);
  const empty = state.turns.length === 0;

  return (
    <>
      <section className="masthead">
        <h1>Ask the market.</h1>
        <p className="lead">
          Type a question the way you&rsquo;d ask a person. Each turn shows the
          tool the agent called before its answer — latency, cache state,
          source, as-of time and disclaimer included, like a conversation.
        </p>
      </section>

      <section className="section" aria-labelledby="agent-h">
        <div className="section__head">
          <h2 id="agent-h">Conversation</h2>
          <span className="note">
            proxied server-side · no key reaches the browser
          </span>
        </div>

        <div className="grid-split">
          <div className="chat">
            <div className="chat__bar">
              <span className="chat__title">
                <span className="dot dot--ok" aria-hidden="true" />
                PSX Agent
              </span>
              <span className="chat__meta">5 tools · Gemini</span>
              <button
                className="chat__clear"
                type="button"
                onClick={onClear}
                disabled={pending || !canClear(state)}
              >
                Clear
              </button>
            </div>

            <div
              className="chat__log"
              ref={logRef}
              role="log"
              aria-live="polite"
              aria-busy={pending}
              aria-label="Conversation transcript"
            >
              {empty ? (
                <div className="chat__empty">
                  Ask about a price, a company&rsquo;s fundamentals, or a sector.
                  <div className="examples" aria-label="Example questions">
                    {EXAMPLE_QUESTIONS.map((example) => (
                      <button
                        key={example.label}
                        type="button"
                        onClick={() => onExample?.(example.question)}
                      >
                        {example.label}
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                state.turns.map((turn) => <Turn key={turn.id} turn={turn} />)
              )}
            </div>

            <form className="chat__composer" onSubmit={onSubmit}>
              <span className="composer__prompt" aria-hidden="true">
                &gt;
              </span>
              <label className="sr-only" htmlFor="ask-input">
                Your question
              </label>
              <input
                id="ask-input"
                name="q"
                type="text"
                autoComplete="off"
                maxLength={1_000}
                placeholder="Ask about a stock or sector…"
                value={input}
                onChange={onChange}
                ref={inputRef}
              />
              <button
                className="btn"
                type="submit"
                disabled={pending || !input.trim()}
              >
                Send
              </button>
            </form>
          </div>

          <aside className="aside" aria-label="How a query resolves">
            <div>
              <div className="minihead">How a query resolves</div>
              <ol className="steps">
                <li>
                  <strong>Read the question</strong>
                  <span>The model picks a tool from the five the server exposes.</span>
                </li>
                <li>
                  <strong>Fill the arguments</strong>
                  <span>Symbols and sectors are resolved from names, not guessed.</span>
                </li>
                <li>
                  <strong>Call and validate</strong>
                  <span>Output is checked against the schema before it is returned.</span>
                </li>
                <li>
                  <strong>Show the call, then the answer</strong>
                  <span>The tool call appears first, followed by the validated response.</span>
                </li>
              </ol>
            </div>
            <div>
              <div className="minihead">Response envelope</div>
              <div className="env">
                <div>
                  <span>as_of</span>
                  <span>source timestamp</span>
                </div>
                <div>
                  <span>source</span>
                  <span>origin reference</span>
                </div>
                <div>
                  <span>disclaimer</span>
                  <span>always present</span>
                </div>
              </div>
            </div>
          </aside>
        </div>
      </section>

      <p className="disclaimer">
        PSX Agent calls the same hosted server an MCP client would. Figures are
        delayed and best-effort, and are not investment advice. The transcript is
        held in memory for this page session only; reloading starts fresh.
      </p>
    </>
  );
}

function Turn({
  turn,
}: {
  turn: AgentUserTurn | AgentPendingTurn | AgentResolvedTurn | AgentFailedTurn;
}) {
  if (turn.role === "user") {
    return (
      <div className="turn turn--user" role="group" aria-label="Your turn">
        <div className="bubble">{turn.content}</div>
      </div>
    );
  }

  if (turn.status === "pending") {
    return (
      <div className="turn turn--agent" role="group" aria-label="Agent turn">
        <div
          className="trace trace--pending"
          role="status"
          aria-label="Agent working"
        >
          <span className="trace__badge">working</span>
          <span className="trace__call">resolving tool…</span>
          <span className="trace__status">…</span>
        </div>
      </div>
    );
  }

  if (turn.status === "failed") {
    return (
      <div className="turn turn--agent" role="group" aria-label="Agent turn">
        {turn.toolCalls.map((call, index) => (
          <Trace key={`${call.name}-${index}`} call={call} />
        ))}
        <div className="error-slip" role="status" aria-label="Agent failure">
          <div className="error-slip__head">
            <span className="trace__badge">tool failed</span>
            <span className="error-slip__kind">{turn.error.kind}</span>
          </div>
          <p className="error-slip__message">{turn.error.message}</p>
        </div>
      </div>
    );
  }

  const meta =
    turn.meta ??
    (turn.results.length > 0 ? resultMeta(turn.results[turn.results.length - 1]) : null);

  return (
    <div className="turn turn--agent" role="group" aria-label="Agent turn">
      {turn.toolCalls.map((call, index) => (
        <Trace key={`${call.name}-${index}`} call={call} />
      ))}
      {turn.results.map((result, index) => (
        <div
          className="result-block"
          key={`${result.tool}-${index}`}
          role="group"
          aria-label="Validated data"
        >
          <Slip result={result} />
          <Provenance meta={resultMeta(result)} />
        </div>
      ))}
      {meta && turn.results.length === 0 ? <Provenance meta={meta} /> : null}
      <div role="group" aria-label="Answer">
        <p className="chat__answer">{formatAnswer(turn.answer)}</p>
      </div>
    </div>
  );
}

/** Keep model answers readable as plain text without exposing Markdown markers. */
export function formatAnswer(answer: string): string {
  return answer
    .replace(/^#{1,6}\s+/gm, "")
    .replace(/^[ \t]*[-*]\s+/gm, "• ")
    .replace(/^[ \t]*-{3,}[ \t]*$/gm, "")
    .replace(/`/g, "")
    .replace(/\*+/g, "")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

function Trace({ call }: { call: AgentToolCall }) {
  const failed = call.status === "failed";
  return (
    <div
      className={`trace${failed ? " trace--failed" : ""}`}
      role="group"
      aria-label={failed ? "Failed tool call" : "Tool call"}
    >
      <span className="trace__badge">{failed ? "tool failed" : "tool call"}</span>
      <span className="trace__call">
        <b>{call.name}</b>
        <code className="trace__args">{JSON.stringify(call.arguments)}</code>
      </span>
      {failed && call.errorKind ? (
        <span className="trace__error">{call.errorKind}</span>
      ) : null}
      <span className="trace__status">
        {formatLatency(call.latencyMs)} · {call.cache}
      </span>
    </div>
  );
}

function Slip({ result }: { result: AgentResult }) {
  return (
    <div className="slip">
      <div className="slip__head">
        <span className="slip__title">{result.title}</span>
        <span className="slip__tool">{result.tool}</span>
      </div>
      <dl className="slip__body">
        {result.rows.map((row, index) => (
          <div className="rline" key={`${row.label}-${index}`}>
            <dt>{row.label || "\u00a0"}</dt>
            <dd className={row.tone ?? ""}>{row.value}</dd>
          </div>
        ))}
      </dl>
      <div className="slip__foot">
        Validated against the tool schema. {result.disclaimer}
      </div>
      <div className="slip__end">END OF RESULT</div>
    </div>
  );
}

function Provenance({
  meta,
}: {
  meta: {
    source: string;
    sourceUrl: string;
    dataTimestamp: string;
    disclaimer: string;
  };
}) {
  const sourceUrl = safeHttpUrl(meta.sourceUrl);
  return (
    <div className="provenance">
      <span>
        <span className="provenance__label">source</span>{" "}
        {sourceUrl ? (
          <a href={sourceUrl} target="_blank" rel="noreferrer">
            {meta.source}
          </a>
        ) : (
          meta.source
        )}
      </span>
      <span>
        <span className="provenance__label">as of</span> {meta.dataTimestamp}
      </span>
      <span className="provenance__note">{meta.disclaimer}</span>
    </div>
  );
}

function resultMeta(result: AgentResult) {
  return {
    source: result.source,
    sourceUrl: result.sourceUrl,
    dataTimestamp: result.dataTimestamp,
    disclaimer: result.disclaimer,
  };
}

function formatLatency(latencyMs: number): string {
  if (!Number.isFinite(latencyMs) || latencyMs < 0) {
    return "n/a";
  }
  if (latencyMs < 1_000) {
    return `${Math.round(latencyMs)} ms`;
  }
  return `${(latencyMs / 1_000).toFixed(1)} s`;
}

function safeHttpUrl(value: string): string {
  if (!value) {
    return "";
  }
  try {
    const url = new URL(value);
    return url.protocol === "http:" || url.protocol === "https:" ? value : "";
  } catch {
    return "";
  }
}
