import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, followRun } from "../api";
import type { RunEvent, RunStatus } from "../types";
import { VerdictCard } from "./VerdictCard";

const DONE = new Set(["succeeded", "failed", "cancelled"]);
const PAUSED = new Set(["waiting_for_answer", "waiting_for_approval"]);

export function ApprovalPrompt({
  approval,
  onDecide,
}: {
  approval: NonNullable<RunStatus["pending_approval"]>;
  onDecide: (decision: "approve" | "decline") => void;
}) {
  return (
    <div className="card approval" role="alertdialog" aria-label="Approval needed">
      <strong>Approval needed:</strong> the next step ({approval.action}) costs about $
      {approval.estimated_cost_usd.toFixed(3)}, with ${approval.budget_remaining_usd.toFixed(3)} of the budget left.
      <div className="row">
        <button type="button" onClick={() => onDecide("approve")}>
          Approve
        </button>
        <button type="button" className="secondary" onClick={() => onDecide("decline")}>
          Decline
        </button>
      </div>
    </div>
  );
}

export function QuestionPrompt({
  question,
  onAnswer,
}: {
  question: NonNullable<RunStatus["pending_question"]>;
  onAnswer: (answer: string) => void;
}) {
  const [answer, setAnswer] = useState("");
  return (
    <form
      className="card question"
      onSubmit={(e) => {
        e.preventDefault();
        if (answer.trim()) onAnswer(answer.trim());
      }}
    >
      <label>
        <strong>Clarifying question:</strong> {question.text}
        <textarea value={answer} onChange={(e) => setAnswer(e.target.value)} rows={3} />
      </label>
      <button type="submit">Answer</button>
    </form>
  );
}

export function describe(event: RunEvent): string {
  const d = event.data as Record<string, unknown>;
  switch (event.type) {
    case "agent_started":
      return `▶ ${event.agent} started (${String(d.stage ?? "")})`;
    case "agent_finished":
      return `✓ ${event.agent} finished${d.retries ? ` after ${d.retries} retries` : ""}`;
    case "tool_call":
      return `🔧 ${event.agent} → ${event.tool}`;
    case "cost_update":
      return `$ spent so far: ${Number(d.spent_usd ?? 0).toFixed(4)}`;
    case "question":
      return "? waiting for your answer";
    case "approval_required":
      return "⏸ waiting for your approval (over budget)";
    case "result":
      return "★ result ready";
    case "error":
      return `✗ ${String(d.message ?? "error")}`;
    default:
      return `${event.type} ${event.agent ?? ""}`;
  }
}

export function RunView({ runId }: { runId: string }) {
  const [status, setStatus] = useState<RunStatus | null>(null);
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [error, setError] = useState<string | null>(null);
  const lastSeq = useRef(-1);

  async function refresh() {
    try {
      setStatus(await api.run(runId));
    } catch (e) {
      setError((e as Error).message);
    }
  }

  useEffect(() => {
    let stop: (() => void) | null = null;
    const listen = () => {
      stop?.();
      stop = followRun(
        runId,
        (event) => {
          if (event.seq <= lastSeq.current) return;
          lastSeq.current = event.seq;
          setEvents((prev) => [...prev, event]);
          if (["result", "question", "approval_required", "error", "agent_finished"].includes(event.type)) {
            void refresh();
          }
        },
        lastSeq.current,
      );
    };
    listen();
    void refresh();
    // The stream ends when the run pauses or finishes; poll gently as a fallback.
    const timer = window.setInterval(() => {
      void refresh();
    }, 4000);
    return () => {
      stop?.();
      window.clearInterval(timer);
    };
  }, [runId]);

  async function resumeWith(action: Promise<RunStatus>) {
    try {
      setStatus(await action);
      lastSeq.current = Math.max(lastSeq.current, events.length ? events[events.length - 1].seq : -1);
      followRun(runId, (event) => {
        if (event.seq <= lastSeq.current) return;
        lastSeq.current = event.seq;
        setEvents((prev) => [...prev, event]);
      }, lastSeq.current);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  const spent = status?.cost_usd ?? 0;
  const running = status && !DONE.has(status.state) && !PAUSED.has(status.state);
  return (
    <div className="run">
      <div className="run-head">
        <span className={`badge state-${status?.state ?? "queued"}`}>{status?.state ?? "starting"}</span>
        <span className="metric">Spend ${spent.toFixed(4)}</span>
        {status?.cache_hit ? <span className="badge stable">served from cache</span> : null}
        {running ? <span className="spinner" aria-label="running" /> : null}
      </div>
      {error ? <p className="error">{error}</p> : null}
      {status?.error ? <p className="error">Run failed: {status.error}</p> : null}

      {status?.pending_question ? (
        <QuestionPrompt
          question={status.pending_question}
          onAnswer={(a) => resumeWith(api.answer(runId, status.pending_question!.question_id, a))}
        />
      ) : null}
      {status?.pending_approval ? (
        <ApprovalPrompt
          approval={status.pending_approval}
          onDecide={(d) => resumeWith(api.approve(runId, status.pending_approval!.approval_id, d))}
        />
      ) : null}

      <details className="card live" open={!!running}>
        <summary>Live agent activity ({events.length} events)</summary>
        <ol className="events" aria-label="Live events">
          {events.map((e) => (
            <li key={e.seq}>
              <span className="muted small">{new Date(e.ts).toLocaleTimeString()}</span> {describe(e)}
            </li>
          ))}
        </ol>
      </details>

      {status?.verdict ? (
        <>
          <VerdictCard verdict={status.verdict} />
          <p>
            <Link to={`/ideas/${status.verdict.idea_id}`}>Open this idea</Link> to challenge a claim or apply a
            change.
          </p>
        </>
      ) : null}

      {status?.kind === "discover" && status.state === "succeeded" ? (
        <section className="card">
          <h3>Ranked ideas</h3>
          {status.ideas.length === 0 ? <p>No idea survived the debate with evidence.</p> : null}
          <ol className="ranked">
            {status.ideas.map((idea) => (
              <li key={idea.idea_id}>
                <span className={`badge verdict-${idea.verdict}`}>{idea.verdict}</span>{" "}
                <Link to={`/ideas/${idea.idea_id}`}>{idea.title}</Link>{" "}
                <span className="muted">
                  {idea.score === null ? "" : `${idea.score.toFixed(1)} · `}
                  {idea.short_reason}
                </span>
                <div className="muted small">gap evidence: {idea.gap_evidence_ids.join(", ") || "—"}</div>
              </li>
            ))}
          </ol>
        </section>
      ) : null}
    </div>
  );
}
