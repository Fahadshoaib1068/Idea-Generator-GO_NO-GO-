import { useEffect, useState } from "react";
import { api } from "../api";
import { DIMENSION_LABELS, type Card, type Dimension, type DimensionScore, type Verdict } from "../types";
import { Icon, Meter, ScoreRing, VERDICT_TEXT } from "./ui";

const VERDICT_BLURB: Record<string, string> = {
  GO: "Strong enough to build. The evidence supports this idea for your time and skills.",
  PIVOT: "Promising, but something needs to change first. See what would make it GO.",
  "NO-GO": "The evidence points against building this as it stands.",
  INSUFFICIENT_EVIDENCE: "There is not enough evidence to decide, so the engine does not guess.",
};

const GATE_LABEL: Record<string, string> = {
  evidence: "Evidence",
  feasibility: "Feasibility",
  risk: "Risk",
  duplicate: "Duplicate",
};

const cardCache = new Map<string, Promise<Card>>();

function loadCard(cardId: string): Promise<Card> {
  let p = cardCache.get(cardId);
  if (!p) {
    p = api.card(cardId);
    p.catch(() => cardCache.delete(cardId));
    cardCache.set(cardId, p);
  }
  return p;
}

function EvidenceLink({ id }: { id: string }) {
  const [card, setCard] = useState<Card | null>(null);
  const cardId = id.split("#")[0];
  useEffect(() => {
    let alive = true;
    loadCard(cardId)
      .then((c) => alive && setCard(c))
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [cardId]);
  return (
    <span className="evidence">
      {card ? (
        <a className="chip chip-link" href={card.url} target="_blank" rel="noreferrer" title={card.summary}>
          <Icon name="link" size={12} />
          {card.name.slice(0, 40)} · {card.source}
        </a>
      ) : (
        <span className="chip" title="Evidence id">
          [{id}]
        </span>
      )}
    </span>
  );
}

function tone(score: number) {
  if (score >= 4) return "good";
  if (score >= 2.5) return "mid";
  return "bad";
}

export function ScoreRow({
  score,
  weight,
  onChallenge,
}: {
  score: DimensionScore;
  weight: number;
  onChallenge?: (score: DimensionScore) => void;
}) {
  return (
    <tr className={score.abstained ? "abstained" : undefined}>
      <td className="dim-name">{DIMENSION_LABELS[score.dimension]}</td>
      <td className="dim-score">
        <div className="score-cell">
          <span className="score-num">{score.abstained ? "—" : score.score.toFixed(1)}</span>
          <Meter value={score.abstained ? 0 : score.score / 5} tone={score.abstained ? "" : tone(score.score)} />
        </div>
      </td>
      <td className="num">{weight}</td>
      <td className="num">{score.confidence.toFixed(2)}</td>
      <td className="dim-why">
        <div>{score.reason || (score.abstained ? "Abstained: no evidence." : "")}</div>
        {score.evidence_ids.length ? (
          <div className="evidence-list">
            {score.evidence_ids.map((id) => (
              <EvidenceLink key={id} id={id} />
            ))}
          </div>
        ) : null}
        <div className="muted small">
          {score.rubric_version} · {score.model}
        </div>
      </td>
      <td className="dim-action">
        {onChallenge && !score.abstained ? (
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => onChallenge(score)}>
            Challenge
          </button>
        ) : null}
      </td>
    </tr>
  );
}

function ThresholdTrack({ verdict }: { verdict: Verdict }) {
  const { T_go, T_no } = verdict.thresholds;
  const pos = verdict.score === null ? null : Math.max(0, Math.min(100, verdict.score));
  return (
    <div className="track-wrap">
      <div className="track">
        <div className="zone zone-nogo" style={{ width: `${T_no}%` }} />
        <div className="zone zone-pivot" style={{ width: `${T_go - T_no}%` }} />
        <div className="zone zone-go" style={{ width: `${100 - T_go}%` }} />
        {pos !== null ? <div className="marker" style={{ left: `${pos}%` }} /> : null}
      </div>
      <div className="track-labels small muted">
        <span>NO-GO &lt; {T_no}</span>
        <span>PIVOT</span>
        <span>GO ≥ {T_go}</span>
      </div>
    </div>
  );
}

export function VerdictCard({
  verdict,
  onChallenge,
  onApplyChange,
}: {
  verdict: Verdict;
  onChallenge?: (score: DimensionScore) => void;
  onApplyChange?: (change: string) => void;
}) {
  const label = VERDICT_TEXT[verdict.verdict] ?? verdict.verdict;
  const insufficient = verdict.verdict === "INSUFFICIENT_EVIDENCE";
  const borderline = verdict.stability === "BORDERLINE";
  return (
    <section className={`card verdict-card tone-${verdict.verdict}`} aria-label="Verdict card">
      <div className="verdict-hero">
        <ScoreRing score={verdict.score} verdict={verdict.verdict} />
        <div className="verdict-main">
          <div className="eyebrow">Verdict · version {verdict.version}</div>
          <div className="verdict-title">
            <span className={`verdict-pill verdict-${verdict.verdict}`} data-testid="verdict-label">
              {label}
            </span>
            <span className={`badge ${borderline ? "borderline" : "stable"}`}>{borderline ? "BORDERLINE" : "STABLE"}</span>
          </div>
          <p className="verdict-blurb">{VERDICT_BLURB[verdict.verdict]}</p>
          <div className="verdict-stats">
            <div className="stat">
              <span className="stat-label">Confidence</span>
              <span className="stat-value">{verdict.confidence.toFixed(2)}</span>
              <Meter value={verdict.confidence} tone={verdict.confidence >= 0.7 ? "good" : verdict.confidence >= 0.5 ? "mid" : "bad"} />
            </div>
            <div className="stat">
              <span className="stat-label">Stability</span>
              <span className="stat-value">
                {verdict.sensitivity.flipped}/{verdict.sensitivity.runs}
              </span>
              <span className="small muted">weight shifts flip it</span>
            </div>
            <div className="stat">
              <span className="stat-label">Floor</span>
              <span className="stat-value">{verdict.thresholds.floor}</span>
              <span className="small muted">minimum per dimension</span>
            </div>
          </div>
          {!insufficient ? <ThresholdTrack verdict={verdict} /> : null}
        </div>
      </div>

      {insufficient ? (
        <div className="notice" role="note">
          <strong>Why insufficient evidence?</strong> The engine does not guess. What was missing:
          <ul>
            {verdict.reasons.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
        </div>
      ) : verdict.reasons.length ? (
        <ul className="reasons">
          {verdict.reasons.map((r) => (
            <li key={r}>{r}</li>
          ))}
        </ul>
      ) : null}

      <h3 className="section-title">Hard gates</h3>
      <div className="gates">
        {Object.entries(verdict.gates).map(([gate, status]) => (
          <span key={gate} className={`gate gate-${status}`} title={GATE_LABEL[gate] ?? gate}>
            <span className="gate-dot" />
            {gate}: {status.replace("_", " ")}
          </span>
        ))}
      </div>

      <h3 className="section-title">Six dimensions</h3>
      <div className="table-wrap">
        <table className="scores">
          <thead>
            <tr>
              <th>Dimension</th>
              <th>Score (1–5)</th>
              <th className="num">Weight</th>
              <th className="num">Conf.</th>
              <th>Why, with evidence</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {verdict.scores.map((s) => (
              <ScoreRow
                key={s.dimension}
                score={s}
                weight={verdict.weights[s.dimension as Dimension] ?? 0}
                onChallenge={onChallenge}
              />
            ))}
          </tbody>
        </table>
      </div>

      {verdict.what_would_make_go.length ? (
        <div className="whatif-box">
          <h3 className="section-title">
            <Icon name="spark" /> What would make this GO?
          </h3>
          <ul className="whatif">
            {verdict.what_would_make_go.map((c) => (
              <li key={c.change}>
                <div>
                  <div className="whatif-change">{c.change}</div>
                  <div className="small muted">
                    New verdict <strong>{c.new_verdict}</strong> at {c.new_score.toFixed(1)}
                  </div>
                </div>
                {onApplyChange ? (
                  <button type="button" className="btn btn-primary btn-sm" onClick={() => onApplyChange(c.change)}>
                    Apply (version {verdict.version + 1})
                  </button>
                ) : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      <p className="footnote small muted">
        <Icon name="shield" size={14} /> Decided by the rule engine, not a language model. Engine {verdict.versions.engine},
        rubrics {verdict.versions.rubrics}, weights {verdict.versions.profile_weights}.
      </p>
    </section>
  );
}
