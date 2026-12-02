import { useState } from "react";
import { api } from "../api";
import { DIMENSION_LABELS, type Card, type Dimension, type DimensionScore, type Verdict } from "../types";

const VERDICT_TEXT: Record<string, string> = {
  GO: "GO",
  PIVOT: "PIVOT",
  "NO-GO": "NO-GO",
  INSUFFICIENT_EVIDENCE: "INSUFFICIENT EVIDENCE",
};

function EvidenceLink({ id }: { id: string }) {
  const [card, setCard] = useState<Card | null>(null);
  const [failed, setFailed] = useState(false);
  const cardId = id.split("#")[0];
  async function open() {
    if (card || failed) return;
    try {
      setCard(await api.card(cardId));
    } catch {
      setFailed(true);
    }
  }
  return (
    <span className="evidence" onMouseEnter={open} onFocus={open}>
      {card ? (
        <a href={card.url} target="_blank" rel="noreferrer" title={card.summary}>
          [{card.name.slice(0, 40)} · {card.source}]
        </a>
      ) : (
        <button type="button" className="link" onClick={open}>
          [{id}]
        </button>
      )}
    </span>
  );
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
      <td>{DIMENSION_LABELS[score.dimension]}</td>
      <td className="num">{score.abstained ? "—" : score.score.toFixed(1)}</td>
      <td className="num">{weight}</td>
      <td className="num">{score.confidence.toFixed(2)}</td>
      <td>
        <div>{score.reason || (score.abstained ? "Abstained: no evidence." : "")}</div>
        <div className="evidence-list">
          {score.evidence_ids.map((id) => (
            <EvidenceLink key={id} id={id} />
          ))}
        </div>
        <div className="muted small">
          {score.rubric_version} · {score.model}
        </div>
      </td>
      <td>
        {onChallenge && !score.abstained ? (
          <button type="button" onClick={() => onChallenge(score)}>
            Challenge
          </button>
        ) : null}
      </td>
    </tr>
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
  return (
    <section className="card verdict-card" aria-label="Verdict card">
      <header className="verdict-header">
        <span className={`badge verdict-${verdict.verdict}`} data-testid="verdict-label">
          {label}
        </span>
        {verdict.stability === "BORDERLINE" ? (
          <span className="badge borderline">BORDERLINE</span>
        ) : (
          <span className="badge stable">STABLE</span>
        )}
        <span className="metric">
          Score <strong>{verdict.score === null ? "—" : verdict.score.toFixed(1)}</strong> / 100
        </span>
        <span className="metric">
          Confidence <strong>{verdict.confidence.toFixed(2)}</strong>
        </span>
        <span className="muted small">
          GO ≥ {verdict.thresholds.T_go}, NO-GO &lt; {verdict.thresholds.T_no}, floor {verdict.thresholds.floor}
        </span>
      </header>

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

      <h4>Hard gates</h4>
      <div className="gates">
        {Object.entries(verdict.gates).map(([gate, status]) => (
          <span key={gate} className={`gate gate-${status}`}>
            {gate}: {status.replace("_", " ")}
          </span>
        ))}
      </div>

      <h4>Six dimensions</h4>
      <table className="scores">
        <thead>
          <tr>
            <th>Dimension</th>
            <th>Score</th>
            <th>Weight</th>
            <th>Conf.</th>
            <th>Why (evidence)</th>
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

      <p className="muted small">
        Stability: {verdict.sensitivity.flipped} of {verdict.sensitivity.runs} sensitivity runs change the
        verdict. Versions: {verdict.versions.engine}, rubrics {verdict.versions.rubrics}, weights{" "}
        {verdict.versions.profile_weights}.
      </p>

      {verdict.what_would_make_go.length ? (
        <>
          <h4>What would make this GO?</h4>
          <ul className="whatif">
            {verdict.what_would_make_go.map((c) => (
              <li key={c.change}>
                {c.change} → <strong>{c.new_verdict}</strong> ({c.new_score.toFixed(1)})
                {onApplyChange ? (
                  <button type="button" onClick={() => onApplyChange(c.change)}>
                    Apply (version {verdict.version + 1})
                  </button>
                ) : null}
              </li>
            ))}
          </ul>
        </>
      ) : null}
    </section>
  );
}
