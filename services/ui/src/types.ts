// Mirrors of the gateway contracts (schemas/api.py, schemas/verdict.py).

export type Dimension =
  | "demand_pain"
  | "competition"
  | "differentiation"
  | "feasibility"
  | "risk"
  | "learning";

export const DIMENSIONS: Dimension[] = [
  "demand_pain",
  "competition",
  "differentiation",
  "feasibility",
  "risk",
  "learning",
];

export const DIMENSION_LABELS: Record<Dimension, string> = {
  demand_pain: "Demand & pain",
  competition: "Competition",
  differentiation: "Differentiation",
  feasibility: "Feasibility (for you)",
  risk: "Risk",
  learning: "Learning & portfolio",
};

export type VerdictLabel = "GO" | "PIVOT" | "NO-GO" | "INSUFFICIENT_EVIDENCE";
export type Goal = "startup" | "portfolio" | "course_project";
export type Compute = "laptop" | "free_gpu" | "paid";

export interface Profile {
  user_id?: string;
  skills: string[];
  hours_per_week: number;
  weeks_available: number;
  team_size: number;
  compute: Compute;
  goal: Goal;
  interests: string[];
}

export interface DimensionScore {
  dimension: Dimension;
  score: number;
  confidence: number;
  evidence_ids: string[];
  features: Record<string, number | string | boolean>;
  reason: string;
  rubric_version: string;
  model: string;
  abstained: boolean;
}

export interface Verdict {
  idea_id: string;
  version: number;
  run_id: string;
  verdict: VerdictLabel;
  stability: "STABLE" | "BORDERLINE";
  score: number | null;
  confidence: number;
  gates: Record<"evidence" | "feasibility" | "risk" | "duplicate", "pass" | "fail" | "not_evaluated">;
  weights: Record<Dimension, number>;
  thresholds: { T_go: number; T_no: number; floor: number };
  scores: DimensionScore[];
  weakest_dimension: Dimension | null;
  what_would_make_go: { change: string; new_score: number; new_verdict: VerdictLabel }[];
  sensitivity: { runs: number; flipped: number };
  versions: { engine: string; rubrics: string; profile_weights: string };
  reasons: string[];
}

export type RunState =
  | "queued"
  | "running"
  | "waiting_for_answer"
  | "waiting_for_approval"
  | "succeeded"
  | "failed"
  | "cancelled";

export interface RankedIdea {
  idea_id: string;
  title: string;
  verdict: VerdictLabel;
  score: number | null;
  short_reason: string;
  gap_evidence_ids: string[];
}

export interface RunStatus {
  run_id: string;
  kind: "discover" | "validate";
  state: RunState;
  cost_usd: number;
  pending_question: { question_id: string; text: string; dimension: Dimension | null } | null;
  pending_approval: {
    approval_id: string;
    action: string;
    estimated_cost_usd: number;
    budget_remaining_usd: number;
  } | null;
  verdict: Verdict | null;
  ideas: RankedIdea[];
  cache_hit: boolean;
  error: string | null;
}

export interface RunEvent {
  run_id: string;
  seq: number;
  type: string;
  agent: string | null;
  tool: string | null;
  cost_usd: number;
  data: Record<string, unknown>;
  ts: string;
}

export interface IdeaSummary {
  idea_id: string;
  title: string;
  source: string;
  latest_version: number;
  latest_verdict: VerdictLabel | null;
  created_at: string;
}

export interface IdeaVersion {
  idea_id: string;
  version: number;
  text: string;
  created_at: string;
  verdict: Verdict | null;
}

export interface CompareResponse {
  idea_a: string;
  idea_b: string;
  rows: { dimension: Dimension; a: number | null; b: number | null }[];
  verdict_a: VerdictLabel | null;
  verdict_b: VerdictLabel | null;
}

export interface ChallengeResponse {
  outcome: "defended" | "removed";
  explanation: string;
  updated_score: DimensionScore | null;
  verdict: Verdict;
}

export interface Card {
  card_id: string;
  name: string;
  summary: string;
  source: string;
  url: string;
  platforms: string[];
}
