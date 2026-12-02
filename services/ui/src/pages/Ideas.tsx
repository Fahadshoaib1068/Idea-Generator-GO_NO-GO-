import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import { RunView } from "../components/RunView";
import { Alert, EmptyState, Icon, Meter, PageHeader, Skeleton, Spinner, VerdictBadge } from "../components/ui";
import { VerdictCard } from "../components/VerdictCard";
import {
  DIMENSION_LABELS,
  type ChallengeResponse,
  type CompareResponse,
  type DimensionScore,
  type IdeaSummary,
  type IdeaVersion,
} from "../types";

const fmtDate = (s: string) => {
  const d = new Date(s);
  return Number.isNaN(d.getTime()) ? "" : d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
};

export function RunPage() {
  const { runId = "" } = useParams();
  return (
    <div className="page">
      <PageHeader
        title="Live run"
        subtitle={
          <>
            Watch the agents work. <span className="mono">{runId}</span>
          </>
        }
      />
      <RunView runId={runId} />
    </div>
  );
}

export function HistoryPage() {
  const [ideas, setIdeas] = useState<IdeaSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pick, setPick] = useState<string[]>([]);
  const [filter, setFilter] = useState("");
  const navigate = useNavigate();

  useEffect(() => {
    api
      .ideas()
      .then(setIdeas)
      .catch((e) => {
        setError((e as Error).message);
        setIdeas([]);
      });
  }, []);

  const toggle = (id: string) => setPick((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id].slice(-2)));
  const shown = (ideas ?? []).filter((i) => i.title.toLowerCase().includes(filter.toLowerCase()));

  return (
    <div className="page">
      <PageHeader
        title="Your ideas"
        subtitle="Every idea you validated or discovered, with its latest verdict. Tick two to compare them."
        actions={
          <button
            type="button"
            className="btn btn-primary"
            disabled={pick.length !== 2}
            onClick={() => navigate(`/compare/${pick[0]}/${pick[1]}`)}
          >
            Compare the two selected {pick.length ? `(${pick.length}/2)` : ""}
          </button>
        }
      />
      {error ? <Alert>{error}</Alert> : null}
      <section className="card">
        {ideas === null ? (
          <Skeleton lines={4} />
        ) : ideas.length === 0 ? (
          <EmptyState title="No ideas yet" icon="spark">
            <Link to="/validate">Validate one</Link> or run <Link to="/discover">Discover</Link>.
          </EmptyState>
        ) : (
          <>
            <input
              className="search"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
              placeholder="Search your ideas"
              aria-label="Search ideas"
            />
            <div className="table-wrap">
              <table className="scores history">
                <thead>
                  <tr>
                    <th>Compare</th>
                    <th>Idea</th>
                    <th>Source</th>
                    <th className="num">Version</th>
                    <th>Latest verdict</th>
                    <th>Created</th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map((i) => (
                    <tr key={i.idea_id} className={pick.includes(i.idea_id) ? "picked" : undefined}>
                      <td>
                        <input
                          type="checkbox"
                          aria-label={`compare ${i.title}`}
                          checked={pick.includes(i.idea_id)}
                          onChange={() => toggle(i.idea_id)}
                        />
                      </td>
                      <td>
                        <Link to={`/ideas/${i.idea_id}`} className="strong-link">
                          {i.title}
                        </Link>
                      </td>
                      <td>
                        <span className="tag">{i.source}</span>
                      </td>
                      <td className="num">v{i.latest_version}</td>
                      <td>
                        <VerdictBadge verdict={i.latest_verdict} small />
                      </td>
                      <td className="muted small">{fmtDate(i.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {shown.length === 0 ? <p className="muted small center">No idea matches “{filter}”.</p> : null}
          </>
        )}
      </section>
    </div>
  );
}

export function IdeaPage() {
  const { ideaId = "" } = useParams();
  const navigate = useNavigate();
  const [versions, setVersions] = useState<IdeaVersion[] | null>(null);
  const [title, setTitle] = useState<string | null>(null);
  const [selected, setSelected] = useState<number | null>(null);
  const [challenging, setChallenging] = useState<DimensionScore | null>(null);
  const [claim, setClaim] = useState("");
  const [challenge, setChallenge] = useState<ChallengeResponse | null>(null);
  const [change, setChange] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .versions(ideaId)
      .then((v) => {
        setVersions(v);
        setSelected(v.length ? v[v.length - 1].version : null);
      })
      .catch((e) => {
        setError((e as Error).message);
        setVersions([]);
      });
    api
      .ideas()
      .then((all) => setTitle(all.find((i) => i.idea_id === ideaId)?.title ?? null))
      .catch(() => undefined);
  }, [ideaId]);

  const current = versions?.find((v) => v.version === selected) ?? null;

  async function applyChange(text: string) {
    if (!current) return;
    setError(null);
    setBusy(true);
    try {
      const run = await api.whatif(ideaId, current.version, text);
      navigate(`/runs/${run.run_id}`);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  async function sendChallenge(e: React.FormEvent) {
    e.preventDefault();
    if (!current || !challenging) return;
    setError(null);
    setBusy(true);
    try {
      setChallenge(await api.challenge(ideaId, current.version, challenging.dimension, claim, challenging.evidence_ids));
      setChallenging(null);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="page">
      <PageHeader
        title={title ?? "Idea"}
        subtitle={
          <>
            <Link to="/ideas">← All ideas</Link> · <span className="mono">{ideaId}</span>
          </>
        }
      />
      {error ? <Alert>{error}</Alert> : null}
      {versions === null ? (
        <div className="card">
          <Skeleton lines={5} />
        </div>
      ) : versions.length === 0 ? (
        <div className="card">
          <EmptyState title="Idea not found">It may belong to another account.</EmptyState>
        </div>
      ) : null}

      {versions && versions.length > 0 ? (
        <div className="tabs" role="tablist" aria-label="Versions">
          {versions.map((v) => (
            <button
              key={v.version}
              type="button"
              role="tab"
              aria-selected={v.version === selected}
              className={`tab ${v.version === selected ? "active" : ""}`}
              onClick={() => {
                setSelected(v.version);
                setChallenge(null);
                setChallenging(null);
              }}
            >
              Version {v.version}
              {v.verdict ? <VerdictBadge verdict={v.verdict.verdict} small /> : null}
            </button>
          ))}
        </div>
      ) : null}

      {current ? (
        <>
          <section className="card idea-text">
            <div className="eyebrow">The idea · version {current.version}</div>
            <p className="pre">{current.text}</p>
          </section>

          {challenge ? (
            <div className={`alert ${challenge.outcome === "defended" ? "alert-success" : "alert-warn"}`} role="status">
              <strong>Challenge {challenge.outcome}.</strong> {challenge.explanation}
            </div>
          ) : null}

          {challenging ? (
            <form className="card prompt prompt-info" onSubmit={sendChallenge} aria-label="Challenge a claim">
              <div className="prompt-icon">
                <Icon name="shield" />
              </div>
              <div className="prompt-body">
                <h3>Challenge the {DIMENSION_LABELS[challenging.dimension]} claim</h3>
                <p className="muted small">
                  The critic re-checks this claim against its evidence. If the evidence does not back it, the score drops and the
                  verdict is decided again.
                </p>
                <textarea value={claim} onChange={(e) => setClaim(e.target.value)} rows={3} />
                <p className="muted small">Evidence: {challenging.evidence_ids.join(", ") || "none"}</p>
                <div className="row">
                  <button type="submit" className="btn btn-primary" disabled={busy}>
                    {busy ? <Spinner /> : null}
                    Ask the critic
                  </button>
                  <button type="button" className="btn btn-secondary" onClick={() => setChallenging(null)}>
                    Cancel
                  </button>
                </div>
              </div>
            </form>
          ) : null}

          {current.verdict ? (
            <VerdictCard
              verdict={challenge?.verdict ?? current.verdict}
              onChallenge={(score) => {
                setChallenging(score);
                setClaim(score.reason);
                window.scrollTo({ top: 0, behavior: "smooth" });
              }}
              onApplyChange={applyChange}
            />
          ) : (
            <div className="card">
              <EmptyState title="No verdict yet">This version is still being validated, or its run failed.</EmptyState>
            </div>
          )}

          <form
            className="card form-card"
            onSubmit={(e) => {
              e.preventDefault();
              if (change.trim()) void applyChange(change.trim());
            }}
          >
            <h3>Try your own change</h3>
            <p className="muted small">Describe a change. It becomes version {current.version + 1} and is validated again.</p>
            <div className="inline-form">
              <input value={change} onChange={(e) => setChange(e.target.value)} placeholder="e.g. narrow to freelancers in design" />
              <button type="submit" className="btn btn-primary" disabled={busy || !change.trim()}>
                Apply and re-validate
              </button>
            </div>
          </form>
        </>
      ) : null}
    </div>
  );
}

export function ComparePage() {
  const { a = "", b = "" } = useParams();
  const [data, setData] = useState<CompareResponse | null>(null);
  const [titles, setTitles] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api.compare(a, b).then(setData).catch((e) => setError((e as Error).message));
    api
      .ideas()
      .then((all) => setTitles(Object.fromEntries(all.map((i) => [i.idea_id, i.title]))))
      .catch(() => undefined);
  }, [a, b]);
  const name = (id: string) => titles[id] ?? id;
  return (
    <div className="page">
      <PageHeader title="Compare ideas" subtitle={<Link to="/ideas">← All ideas</Link>} />
      {error ? <Alert>{error}</Alert> : null}
      {!data && !error ? (
        <div className="card">
          <Skeleton lines={6} />
        </div>
      ) : null}
      {data ? (
        <section className="card">
          <div className="compare-head">
            <div />
            <div className="compare-col">
              <Link to={`/ideas/${data.idea_a}`} className="strong-link">
                {name(data.idea_a)}
              </Link>
              <VerdictBadge verdict={data.verdict_a} small />
            </div>
            <div className="compare-col">
              <Link to={`/ideas/${data.idea_b}`} className="strong-link">
                {name(data.idea_b)}
              </Link>
              <VerdictBadge verdict={data.verdict_b} small />
            </div>
          </div>
          {data.rows.map((r) => {
            const winA = r.a !== null && r.b !== null && r.a > r.b;
            const winB = r.a !== null && r.b !== null && r.b > r.a;
            return (
              <div key={r.dimension} className="compare-row">
                <div className="dim-name">{DIMENSION_LABELS[r.dimension]}</div>
                <div className={`compare-cell ${winA ? "win" : ""}`}>
                  <span className="score-num">{r.a ?? "—"}</span>
                  <Meter value={(r.a ?? 0) / 5} tone={winA ? "good" : ""} />
                </div>
                <div className={`compare-cell ${winB ? "win" : ""}`}>
                  <span className="score-num">{r.b ?? "—"}</span>
                  <Meter value={(r.b ?? 0) / 5} tone={winB ? "good" : ""} />
                </div>
              </div>
            );
          })}
        </section>
      ) : null}
    </div>
  );
}
