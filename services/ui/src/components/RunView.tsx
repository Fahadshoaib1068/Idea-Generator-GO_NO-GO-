import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, followRun } from "../api";
import type { RunEvent, RunStatus } from "../types";
import { Alert, EmptyState, Icon, Skeleton, Spinner, VerdictBadge } from "./ui";
import { VerdictCard } from "./VerdictCard";

const DONE = new Set(["succeeded", "failed", "cancelled"]);
const PAUSED = new Set(["waiting_for_answer", "waiting_for_approval"]);

const STATE_TEXT: Record<string, string> = {
  queued: "Queued",
  running: "Running",
  waiting_for_answer: "Needs your answer",
  waiting_for_approval: "Needs your approval",
  succeeded: "Finished",
  failed: "Failed",
  cancelled: "Cancelled",
};

const AGENT_TEXT: Record<string, string> = {
  orchestrator: "Orchestrator",
  clarifier: "Clarifier",
  analyst: "Niche analyst",
  niche_analyst: "Niche analyst",
  ideator: "Ideator",
  gap_analyst: "Gap analyst",
  skeptic: "Skeptic",
  kb_search: "Evidence search",
  scouts: "Scouts",
  demand_pain_scorer: "Demand scorer",
  competition_differentiation_scorer: "Competition scorer",
  feasibility_scorer: "Feasibility scorer",
  risk_scorer: "Risk scorer",
  verdict_engine: "Verdict engine",
  critic: "Critic",
};

const agentName = (a: string | null) => (a ? (AGENT_TEXT[a] ?? a.replace(/_/g, " ")) : "System");

export function ApprovalPrompt({
  approval,
  onDecide,
}: {
  approval: NonNullable<RunStatus["pending_approval"]>;
  onDecide: (decision: "approve" | "decline") => void;
}) {
  return (
    <div className="card prompt prompt-warn" role="alertdialog" aria-label="Approval needed">
      <div className="prompt-icon">
        <Icon name="bolt" />
      </div>
      <div className="prompt-body">
        <h3>Approval needed</h3>
        <p>
          The next step ({approval.action}) costs about ${approval.estimated_cost_usd.toFixed(3)}, with $
          {approval.budget_remaining_usd.toFixed(3)} of the budget left.
        </p>
        <div className="row">
          <button type="button" className="btn btn-primary" onClick={() => onDecide("approve")}>
            Approve
          </button>
          <button type="button" className="btn btn-secondary" onClick={() => onDecide("decline")}>
            Decline
          </button>
        </div>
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
      className="card prompt prompt-info"
      onSubmit={(e) => {
        e.preventDefault();
        if (answer.trim()) onAnswer(answer.trim());
      }}
    >
      <div className="prompt-icon">?</div>
      <div className="prompt-body">
        <h3>A quick question</h3>
        <label className="field">
          <span>{question.text}</span>
          <textarea value={answer} onChange={(e) => setAnswer(e.target.value)} rows={3} placeholder="Type your answer" />
        </label>
        <button type="submit" className="btn btn-primary">
          Answer
        </button>
      </div>
    </form>
  );
}

export function describe(event: RunEvent): string {
  const d = event.data as Record<string, unknown>;
  switch (event.type) {
    case "agent_started":
      return `${event.agent} started (${String(d.stage ?? "")})`;
    case "agent_finished":
      return `${event.agent} finished${d.retries ? ` after ${d.retries} retries` : ""}`;
    case "tool_call":
      return `${event.agent} called ${event.tool}`;
    case "cost_update":
      return `Spent so far: $${Number(d.spent_usd ?? 0).toFixed(4)}`;
    case "question":
      return "Waiting for your answer";
    case "approval_required":
      return "Waiting for your approval (over budget)";
    case "result":
      return "Result ready";
    case "error":
      return `Error: ${String(d.message ?? "error")}`;
    default:
      return `${event.type} ${event.agent ?? ""}`;
  }
}

function eventTone(type: string) {
  if (type === "agent_finished" || type === "result") return "done";
  if (type === "error") return "bad";
  if (type === "question" || type === "approval_required") return "warn";
  if (type === "tool_call") return "tool";
  return "info";
}

function prettyEvent(event: RunEvent) {
  const text = describe(event);
  return event.agent ? text.replace(event.agent, agentName(event.agent)) : text;
}

/** One chip per agent, showing whether it is still working or done. */
function AgentBoard({ events }: { events: RunEvent[] }) {
  const state = new Map<string, "running" | "done">();
  for (const e of events) {
    if (!e.agent || e.agent === "orchestrator") continue;
    if (e.type === "agent_started") state.set(e.agent, "running");
    if (e.type === "agent_finished") state.set(e.agent, "done");
  }
  if (!state.size) return null;
  return (
    <div className="agents">
      {[...state.entries()].map(([agent, s]) => (
        <span key={agent} className={`agent agent-${s}`}>
          {s === "running" ? <Spinner label={`${agentName(agent)} working`} /> : <span className="agent-check">✓</span>}
          {agentName(agent)}
        </span>
      ))}
    </div>
  );
}

export function RunView({ runId }: { runId: string }) {
  const [status, setStatus] = useState<RunStatus | null>(null);
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [showLog, setShowLog] = useState(false);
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
      followRun(
        runId,
        (event) => {
          if (event.seq <= lastSeq.current) return;
          lastSeq.current = event.seq;
          setEvents((prev) => [...prev, event]);
        },
        lastSeq.current,
      );
    } catch (e) {
      setError((e as Error).message);
    }
  }

  const spent = status?.cost_usd ?? 0;
  const state = status?.state ?? "queued";
  const running = !DONE.has(state) && !PAUSED.has(state);
  const visible = events.filter((e) => e.type !== "cost_update" && e.agent !== "orchestrator");
  const shown = showLog ? visible : visible.slice(-8);

  return (
    <div className="run">
      <div className="card run-status">
        <div className="run-status-main">
          <span className={`state state-${state}`}>
            {running ? <Spinner /> : null}
            {STATE_TEXT[state] ?? state}
          </span>
          <span className="run-kind">{status?.kind === "discover" ? "Discover" : status ? "Validate" : ""}</span>
          {status?.cache_hit ? <span className="badge stable">served from cache</span> : null}
        </div>
        <div className="run-metrics">
          <div>
            <span className="stat-label">Spend</span>
            <span className="stat-value">${spent.toFixed(4)}</span>
          </div>
          <div>
            <span className="stat-label">Events</span>
            <span className="stat-value">{visible.length}</span>
          </div>
        </div>
      </div>

      {error ? <Alert>{error}</Alert> : null}
      {status?.error ? <Alert>Run failed: {status.error}</Alert> : null}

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

      <section className="card live">
        <div className="card-head">
          <h3>Live agent activity</h3>
          {visible.length > 8 ? (
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setShowLog(!showLog)}>
              {showLog ? "Show latest" : `Show all ${visible.length}`}
            </button>
          ) : null}
        </div>
        <AgentBoard events={events} />
        {visible.length === 0 ? (
          running ? (
            <Skeleton lines={3} />
          ) : (
            <p className="muted small">No activity recorded.</p>
          )
        ) : (
          <ol className="timeline" aria-label="Live events">
            {shown.map((e) => (
              <li key={e.seq} className={`tl tl-${eventTone(e.type)}`}>
                <span className="tl-dot" />
                <span className="tl-text">{prettyEvent(e)}</span>
                <span className="tl-time">{new Date(e.ts).toLocaleTimeString()}</span>
              </li>
            ))}
          </ol>
        )}
      </section>

      {running && !status?.verdict && status?.kind !== "discover" ? (
        <div className="card">
          <Skeleton lines={4} />
          <p className="muted small center">The agents are gathering evidence and scoring. This usually takes under a minute.</p>
        </div>
      ) : null}

      {status?.verdict ? (
        <>
          <VerdictCard verdict={status.verdict} />
          <div className="cta">
            <div>
              <strong>Want to dig deeper?</strong>
              <div className="muted small">Challenge a claim, or apply a change to make version 2.</div>
            </div>
            <Link className="btn btn-primary" to={`/ideas/${status.verdict.idea_id}`}>
              Open this idea <Icon name="arrow" size={16} />
            </Link>
          </div>
        </>
      ) : null}

      {status?.kind === "discover" && status.state === "succeeded" ? (
        <section>
          <h2 className="section-title big">Ranked ideas</h2>
          {status.ideas.length === 0 ? (
            <div className="card">
              <EmptyState title="No idea survived the debate">
                The Skeptic rejected every idea that lacked evidence. Try another niche.
              </EmptyState>
            </div>
          ) : (
            <ol className="ranked">
              {status.ideas.map((idea, i) => (
                <li key={idea.idea_id} className={`card idea-card tone-${idea.verdict}`}>
                  <div className="rank">{i + 1}</div>
                  <div className="idea-body">
                    <div className="idea-title-row">
                      <Link to={`/ideas/${idea.idea_id}`} className="idea-title">
                        {idea.title}
                      </Link>
                      <VerdictBadge verdict={idea.verdict} small />
                      {idea.score !== null ? <span className="idea-score">{idea.score.toFixed(1)}</span> : null}
                    </div>
                    <p className="idea-reason">{idea.short_reason}</p>
                    <div className="small muted">
                      {idea.gap_evidence_ids.length} gap evidence card{idea.gap_evidence_ids.length === 1 ? "" : "s"}
                    </div>
                  </div>
                  <Link className="btn btn-secondary btn-sm" to={`/ideas/${idea.idea_id}`}>
                    Open
                  </Link>
                </li>
              ))}
            </ol>
          )}
        </section>
      ) : null}
    </div>
  );
}
