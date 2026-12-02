import type { ReactNode } from "react";
import type { VerdictLabel } from "../types";

/** Small shared building blocks: icons, page header, empty and loading states, meters. */

const PATHS: Record<string, string> = {
  home: "M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z",
  compass: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zm3.5 5.5-2 5-5 2 2-5z",
  check: "M9 12.5 11 14.5 15.5 10M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z",
  history: "M3 12a9 9 0 1 0 3-6.7M3 4v5h5M12 7v5l3 2",
  user: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zm-7 9a7 7 0 0 1 14 0",
  logout: "M15 4h4a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1h-4M10 16l-4-4 4-4M6 12h10",
  bolt: "M13 2 4 14h7l-1 8 9-12h-7z",
  spark: "M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18M6 18l2.5-2.5M15.5 8.5 18 6",
  shield: "M12 3 4 6v6c0 4.5 3.4 8.3 8 9 4.6-.7 8-4.5 8-9V6z",
  arrow: "M5 12h14M13 6l6 6-6 6",
  link: "M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1",
  inbox: "M3 13h5l1.5 3h5L16 13h5M5 5h14l2 8v6a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1v-6z",
};

export function Icon({ name, size = 18 }: { name: keyof typeof PATHS | string; size?: number }) {
  return (
    <svg
      className="icon"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.8}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={PATHS[name] ?? PATHS.spark} />
    </svg>
  );
}

export function PageHeader({ title, subtitle, actions }: { title: ReactNode; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="page-header">
      <div>
        <h1>{title}</h1>
        {subtitle ? <p className="subtitle">{subtitle}</p> : null}
      </div>
      {actions ? <div className="page-actions">{actions}</div> : null}
    </div>
  );
}

export function EmptyState({ title, children, icon = "inbox" }: { title: string; children?: ReactNode; icon?: string }) {
  return (
    <div className="empty">
      <div className="empty-icon">
        <Icon name={icon} size={26} />
      </div>
      <h3>{title}</h3>
      {children ? <div className="muted">{children}</div> : null}
    </div>
  );
}

export function Skeleton({ lines = 3 }: { lines?: number }) {
  return (
    <div className="skeleton" aria-label="Loading">
      {Array.from({ length: lines }, (_, i) => (
        <div key={i} className="skeleton-line" style={{ width: `${90 - i * 15}%` }} />
      ))}
    </div>
  );
}

export function Spinner({ label = "Working" }: { label?: string }) {
  return <span className="spinner" role="status" aria-label={label} />;
}

export function Alert({ tone = "error", children }: { tone?: "error" | "success" | "info" | "warn"; children: ReactNode }) {
  return <div className={`alert alert-${tone}`}>{children}</div>;
}

/** A 0..1 horizontal meter. */
export function Meter({ value, tone }: { value: number; tone?: string }) {
  const pct = Math.max(0, Math.min(1, value)) * 100;
  return (
    <div className="meter" aria-hidden="true">
      <div className={`meter-fill ${tone ?? ""}`} style={{ width: `${pct}%` }} />
    </div>
  );
}

export const VERDICT_TEXT: Record<string, string> = {
  GO: "GO",
  PIVOT: "PIVOT",
  "NO-GO": "NO-GO",
  INSUFFICIENT_EVIDENCE: "INSUFFICIENT EVIDENCE",
};

export function VerdictBadge({ verdict, small }: { verdict: VerdictLabel | string | null; small?: boolean }) {
  if (!verdict) return <span className="badge badge-none">no verdict</span>;
  return (
    <span className={`badge verdict-${verdict} ${small ? "badge-sm" : ""}`}>{VERDICT_TEXT[verdict] ?? verdict}</span>
  );
}

/** Circular gauge for the 0..100 total score. */
export function ScoreRing({ score, verdict }: { score: number | null; verdict: string }) {
  const r = 52;
  const c = 2 * Math.PI * r;
  const pct = score === null ? 0 : Math.max(0, Math.min(100, score)) / 100;
  return (
    <div className={`ring ring-${verdict}`}>
      <svg viewBox="0 0 120 120" aria-hidden="true">
        <circle cx="60" cy="60" r={r} className="ring-track" />
        <circle
          cx="60"
          cy="60"
          r={r}
          className="ring-value"
          strokeDasharray={`${c * pct} ${c}`}
          transform="rotate(-90 60 60)"
        />
      </svg>
      <div className="ring-label">
        <span className="ring-score">{score === null ? "—" : score.toFixed(1)}</span>
        <span className="ring-unit">/ 100</span>
      </div>
    </div>
  );
}
