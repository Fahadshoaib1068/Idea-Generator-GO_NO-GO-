import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import { RunView } from "../components/RunView";
import { VerdictCard } from "../components/VerdictCard";
import {
  DIMENSION_LABELS,
  type ChallengeResponse,
  type CompareResponse,
  type DimensionScore,
  type IdeaSummary,
  type IdeaVersion,
} from "../types";

export function RunPage() {
  const { runId = "" } = useParams();
  return (
    <div>
      <h2>Run {runId}</h2>
      <RunView runId={runId} />
    </div>
  );
}

export function HistoryPage() {
  const [ideas, setIdeas] = useState<IdeaSummary[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [pick, setPick] = useState<string[]>([]);
  const navigate = useNavigate();

  useEffect(() => {
    api.ideas().then(setIdeas).catch((e) => setError((e as Error).message));
  }, []);

  const toggle = (id: string) =>
    setPick((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id].slice(-2)));

  return (
    <section className="card">
      <h2>Your ideas</h2>
      {error ? <p className="error">{error}</p> : null}
      {ideas.length === 0 ? <p>No ideas yet. Validate one or run Discover.</p> : null}
      <table className="scores">
        <thead>
          <tr>
            <th>Compare</th>
            <th>Idea</th>
            <th>Source</th>
            <th>Version</th>
            <th>Latest verdict</th>
          </tr>
        </thead>
        <tbody>
          {ideas.map((i) => (
            <tr key={i.idea_id}>
              <td>
                <input
                  type="checkbox"
                  aria-label={`compare ${i.title}`}
                  checked={pick.includes(i.idea_id)}
                  onChange={() => toggle(i.idea_id)}
                />
              </td>
              <td>
                <Link to={`/ideas/${i.idea_id}`}>{i.title}</Link>
              </td>
              <td>{i.source}</td>
              <td className="num">{i.latest_version}</td>
              <td>
                {i.latest_verdict ? <span className={`badge verdict-${i.latest_verdict}`}>{i.latest_verdict}</span> : "—"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <button type="button" disabled={pick.length !== 2} onClick={() => navigate(`/compare/${pick[0]}/${pick[1]}`)}>
        Compare the two selected
      </button>
    </section>
  );
}

export function IdeaPage() {
  const { ideaId = "" } = useParams();
  const navigate = useNavigate();
  const [versions, setVersions] = useState<IdeaVersion[]>([]);
  const [selected, setSelected] = useState<number | null>(null);
  const [challenging, setChallenging] = useState<DimensionScore | null>(null);
  const [claim, setClaim] = useState("");
  const [challenge, setChallenge] = useState<ChallengeResponse | null>(null);
  const [change, setChange] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .versions(ideaId)
      .then((v) => {
        setVersions(v);
        setSelected(v.length ? v[v.length - 1].version : null);
      })
      .catch((e) => setError((e as Error).message));
  }, [ideaId]);

  const current = versions.find((v) => v.version === selected) ?? null;

  async function applyChange(text: string) {
    if (!current) return;
    setError(null);
    try {
      const run = await api.whatif(ideaId, current.version, text);
      navigate(`/runs/${run.run_id}`);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function sendChallenge(e: React.FormEvent) {
    e.preventDefault();
    if (!current || !challenging) return;
    setError(null);
    try {
      setChallenge(
        await api.challenge(ideaId, current.version, challenging.dimension, claim, challenging.evidence_ids),
      );
      setChallenging(null);
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <div>
      <h2>Idea {ideaId}</h2>
      {error ? <p className="error">{error}</p> : null}
      <div className="row">
        {versions.map((v) => (
          <button
            key={v.version}
            type="button"
            className={v.version === selected ? "" : "secondary"}
            onClick={() => {
              setSelected(v.version);
              setChallenge(null);
            }}
          >
            Version {v.version} {v.verdict ? `· ${v.verdict.verdict}` : ""}
          </button>
        ))}
      </div>
      {current ? (
        <>
          <p className="card pre">{current.text}</p>
          {current.verdict ? (
            <VerdictCard
              verdict={challenge?.verdict ?? current.verdict}
              onChallenge={(score) => {
                setChallenging(score);
                setClaim(score.reason);
              }}
              onApplyChange={applyChange}
            />
          ) : (
            <p>This version has no verdict yet.</p>
          )}
          {challenge ? (
            <div className={`card ${challenge.outcome === "defended" ? "ok" : "notice"}`} role="status">
              <strong>Challenge {challenge.outcome}.</strong> {challenge.explanation}
            </div>
          ) : null}
          {challenging ? (
            <form className="card" onSubmit={sendChallenge} aria-label="Challenge a claim">
              <h4>Challenge the {DIMENSION_LABELS[challenging.dimension]} claim</h4>
              <textarea value={claim} onChange={(e) => setClaim(e.target.value)} rows={3} />
              <p className="muted small">Evidence: {challenging.evidence_ids.join(", ")}</p>
              <div className="row">
                <button type="submit">Ask the critic</button>
                <button type="button" className="secondary" onClick={() => setChallenging(null)}>
                  Cancel
                </button>
              </div>
            </form>
          ) : null}
          <form
            className="card"
            onSubmit={(e) => {
              e.preventDefault();
              if (change.trim()) void applyChange(change.trim());
            }}
          >
            <h4>Apply your own change (creates version {current.version + 1})</h4>
            <input value={change} onChange={(e) => setChange(e.target.value)} placeholder="e.g. narrow to freelancers in design" />
            <button type="submit">Apply and re-validate</button>
          </form>
        </>
      ) : null}
    </div>
  );
}

export function ComparePage() {
  const { a = "", b = "" } = useParams();
  const [data, setData] = useState<CompareResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api.compare(a, b).then(setData).catch((e) => setError((e as Error).message));
  }, [a, b]);
  return (
    <section className="card">
      <h2>Compare</h2>
      {error ? <p className="error">{error}</p> : null}
      {data ? (
        <table className="scores">
          <thead>
            <tr>
              <th>Dimension</th>
              <th>
                <Link to={`/ideas/${data.idea_a}`}>{data.idea_a}</Link> ({data.verdict_a ?? "—"})
              </th>
              <th>
                <Link to={`/ideas/${data.idea_b}`}>{data.idea_b}</Link> ({data.verdict_b ?? "—"})
              </th>
            </tr>
          </thead>
          <tbody>
            {data.rows.map((r) => (
              <tr key={r.dimension}>
                <td>{DIMENSION_LABELS[r.dimension]}</td>
                <td className="num">{r.a ?? "—"}</td>
                <td className="num">{r.b ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
    </section>
  );
}
