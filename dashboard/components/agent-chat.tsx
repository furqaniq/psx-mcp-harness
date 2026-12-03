"use client";

import {
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type FormEvent,
} from "react";
import type {
  AgentFailureBody,
  AgentHistoryMessage,
  AgentResponseBody,
} from "../lib/agent-contract";
import { isAgentResponseBody } from "../lib/agent-contract";
import {
  clearChat,
  hasPendingTurn,
  historyFromTurns,
  initialChatState,
  resolveTurn,
  submitQuestion,
} from "../lib/agent-state";
import { AgentChatView } from "./agent-chat-view";

export function AgentChat() {
  const [state, setState] = useState(initialChatState);
  const [input, setInput] = useState("");
  const logRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const inFlightRef = useRef(false);

  useEffect(() => {
    const log = logRef.current;
    if (!log) {
      return;
    }
    const reduceMotion =
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (reduceMotion) {
      log.scrollTop = log.scrollHeight;
    } else {
      log.scrollTo({ top: log.scrollHeight, behavior: "smooth" });
    }
  }, [state.turns]);

  function send(rawQuestion: string) {
    const question = rawQuestion.trim();
    if (!question || hasPendingTurn(state) || inFlightRef.current) {
      return;
    }

    const history = historyFromTurns(state);
    const submitted = submitQuestion(state, question);
    if (!submitted.pendingId) {
      return;
    }

    inFlightRef.current = true;
    setState(submitted.state);
    setInput("");
    void requestTurn(question, history, submitted.pendingId).finally(() => {
      inFlightRef.current = false;
    });
  }

  async function requestTurn(
    question: string,
    history: AgentHistoryMessage[],
    pendingId: string,
  ) {
    let body: AgentResponseBody;
    try {
      const response = await fetch("/api/agent", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ question, history }),
        signal: AbortSignal.timeout(60_000),
      });
      const text = await response.text();
      let parsed: unknown = null;
      try {
        parsed = text ? JSON.parse(text) : null;
      } catch {
        parsed = null;
      }
      body = isAgentResponseBody(parsed)
        ? parsed
        : failureBody(
            "invalid_response",
            `The agent route returned HTTP ${response.status} without a typed JSON body.`,
          );
    } catch (error) {
      body = failureBody(
        "network_error",
        error instanceof Error
          ? `Could not reach the agent route: ${error.message}`
          : "Could not reach the agent route.",
      );
    }

    setState((current) => resolveTurn(current, pendingId, body));
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    send(input);
  }

  function handleChange(event: ChangeEvent<HTMLInputElement>) {
    setInput(event.target.value);
  }

  function handleClear() {
    if (hasPendingTurn(state)) {
      return;
    }
    setState(clearChat());
    setInput("");
    inputRef.current?.focus();
  }

  function handleExample(question: string) {
    setInput(question);
    send(question);
  }

  return (
    <AgentChatView
      state={state}
      input={input}
      logRef={logRef}
      inputRef={inputRef}
      onChange={handleChange}
      onSubmit={handleSubmit}
      onClear={handleClear}
      onExample={handleExample}
    />
  );
}

function failureBody(kind: string, message: string): AgentFailureBody {
  return {
    ok: false,
    error: { kind, message },
    toolCalls: [],
    results: [],
  };
}
