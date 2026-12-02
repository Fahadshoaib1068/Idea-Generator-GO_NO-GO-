import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { apiBase, parseSse } from "../api";
import { ApprovalPrompt, describe as describeEvent, QuestionPrompt } from "../components/RunView";
import { VerdictCard } from "../components/VerdictCard";
import { DIMENSIONS, type Verdict } from "../types";

function verdict(overrides: Partial<Verdict> = {}): Verdict {
  return {
    idea_id: "idea_1",
    version: 1,
    run_id: "run_1",
    verdict: "GO",
    stability: "BORDERLINE",
    score: 70.5,
    confidence: 0.84,
    gates: { evidence: "pass", feasibility: "pass", risk: "pass", duplicate: "pass" },
    weights: { demand_pain: 15, competition: 15, differentiation: 15, feasibility: 25, risk: 10, learning: 20 },
    thresholds: { T_go: 70, T_no: 50, floor: 1.5 },
    scores: DIMENSIONS.map((d) => ({
      dimension: d,
      score: d === "competition" ? 2 : 4,
      confidence: 0.8,
      evidence_ids: [`card_${d}#c0`],
      features: {},
      reason: `Reason for ${d}`,
      rubric_version: `${d}@v1`,
      model: "rules@v1",
      abstained: false,
    })),
    weakest_dimension: "competition",
    what_would_make_go: [{ change: "Raise competition from 2 to 3", new_score: 73.5, new_verdict: "GO" }],
    sensitivity: { runs: 14, flipped: 4 },
    versions: { engine: "m11@v1", rubrics: "r1", profile_weights: "w1" },
    reasons: ["Borderline: feasibility weight lower by 20% gives PIVOT"],
    ...overrides,
  };
}

describe("VerdictCard (U6, U7, U8, U10)", () => {
  it("shows verdict, stability, gates, six scores with evidence, weights and confidence", () => {
    render(<VerdictCard verdict={verdict()} />);
    expect(screen.getByTestId("verdict-label")).toHaveTextContent("GO");
    expect(screen.getByText("BORDERLINE")).toBeInTheDocument();
    expect(screen.getByText("70.5")).toBeInTheDocument();
    expect(screen.getByText("0.84")).toBeInTheDocument();
    expect(screen.getByText(/evidence: pass/)).toBeInTheDocument();
    expect(screen.getAllByRole("row")).toHaveLength(7); // header + six dimensions
    expect(screen.getByText("[card_competition#c0]")).toBeInTheDocument();
    expect(screen.getByText("25")).toBeInTheDocument(); // feasibility weight
  });

  it("offers what-would-make-GO changes and challenges per score", () => {
    const apply = vi.fn();
    const challenge = vi.fn();
    render(<VerdictCard verdict={verdict()} onApplyChange={apply} onChallenge={challenge} />);
    fireEvent.click(screen.getByText("Apply (version 2)"));
    expect(apply).toHaveBeenCalledWith("Raise competition from 2 to 3");
    fireEvent.click(screen.getAllByText("Challenge")[0]);
    expect(challenge).toHaveBeenCalledWith(expect.objectContaining({ dimension: "demand_pain" }));
  });

  it("explains INSUFFICIENT EVIDENCE instead of guessing", () => {
    render(
      <VerdictCard
        verdict={verdict({
          verdict: "INSUFFICIENT_EVIDENCE",
          score: null,
          stability: "STABLE",
          gates: { evidence: "fail", feasibility: "not_evaluated", risk: "not_evaluated", duplicate: "not_evaluated" },
          reasons: ["Evidence gate: 1 sources on 1 platform(s); needs 3 sources on 2 platforms."],
          what_would_make_go: [],
        })}
      />,
    );
    expect(screen.getByText("INSUFFICIENT EVIDENCE")).toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveTextContent("does not guess");
    expect(screen.getByRole("note")).toHaveTextContent("needs 3 sources on 2 platforms");
  });
});

describe("Run prompts (U4, U5)", () => {
  it("states the cost and waits for approve or decline", () => {
    const decide = vi.fn();
    render(
      <ApprovalPrompt
        approval={{ approval_id: "a1", action: "deep_search:evidence", estimated_cost_usd: 0.06, budget_remaining_usd: 0.04 }}
        onDecide={decide}
      />,
    );
    expect(screen.getByRole("alertdialog")).toHaveTextContent("0.060");
    fireEvent.click(screen.getByText("Decline"));
    expect(decide).toHaveBeenCalledWith("decline");
  });

  it("sends the answer to a clarifying question", () => {
    const answer = vi.fn();
    render(<QuestionPrompt question={{ question_id: "q1", text: "Who is the user?", dimension: null }} onAnswer={answer} />);
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "First-year students" } });
    fireEvent.click(screen.getByText("Answer"));
    expect(answer).toHaveBeenCalledWith("First-year students");
  });

  it("describes live agent events (U3)", () => {
    const base = { run_id: "run_1", seq: 1, tool: null, cost_usd: 0, ts: "2026-12-02T10:00:00Z" };
    expect(describeEvent({ ...base, type: "agent_started", agent: "ideator", data: { stage: "debate1" } })).toContain(
      "ideator started",
    );
    expect(describeEvent({ ...base, type: "cost_update", agent: null, data: { spent_usd: 0.0123 } })).toContain(
      "0.0123",
    );
  });
});

describe("API client", () => {
  it("parses server-sent events across chunk boundaries", () => {
    const event = { run_id: "run_1", seq: 3, type: "result", agent: null, tool: null, cost_usd: 0, data: {}, ts: "x" };
    const text = `id: 3\nevent: result\ndata: ${JSON.stringify(event)}\n\nid: 4\nevent: res`;
    const parsed = parseSse(text);
    expect(parsed.events).toHaveLength(1);
    expect(parsed.events[0].seq).toBe(3);
    expect(parsed.rest).toBe("id: 4\nevent: res");
  });

  it("takes the API address from the runtime config", () => {
    window.__CONFIG__ = { apiBase: "https://api.example.test/api/v1/" };
    expect(apiBase()).toBe("https://api.example.test/api/v1");
    window.__CONFIG__ = undefined;
    expect(apiBase()).toBe("/api/v1");
  });

  it("renders routes without crashing", () => {
    render(
      <MemoryRouter>
        <VerdictCard verdict={verdict({ what_would_make_go: [] })} />
      </MemoryRouter>,
    );
    expect(screen.queryByText("What would make this GO?")).not.toBeInTheDocument();
  });
});
