import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { Alert, Icon, PageHeader, Spinner } from "../components/ui";

const NICHE_EXAMPLES = ["task management", "freelance invoicing", "study tools", "personal finance", "developer tools"];

function Steps({ items }: { items: string[] }) {
  return (
    <ol className="steps">
      {items.map((s, i) => (
        <li key={s}>
          <span className="step-num">{i + 1}</span>
          <span>{s}</span>
        </li>
      ))}
    </ol>
  );
}

export function DiscoverPage() {
  const navigate = useNavigate();
  const [niche, setNiche] = useState("");
  const [maxIdeas, setMaxIdeas] = useState(3);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function start(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const run = await api.discover(niche.trim() || null, maxIdeas);
      navigate(`/runs/${run.run_id}`);
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  return (
    <div className="page">
      <PageHeader title="Discover ideas" subtitle="Let the agents find project ideas in real market gaps that fit your profile." />
      <div className="split">
        <form className="card form-card" onSubmit={start} aria-label="Discover">
          <label className="field">
            <span>Niche (optional)</span>
            <input value={niche} onChange={(e) => setNiche(e.target.value)} placeholder="Leave empty to use your interests" />
          </label>
          <div className="chips">
            {NICHE_EXAMPLES.map((n) => (
              <button key={n} type="button" className={`chip chip-button ${niche === n ? "chip-on" : ""}`} onClick={() => setNiche(n)}>
                {n}
              </button>
            ))}
          </div>
          <label className="field">
            <span>How many ideas</span>
            <div className="segmented">
              {[1, 2, 3, 4, 5].map((n) => (
                <button key={n} type="button" className={maxIdeas === n ? "on" : ""} onClick={() => setMaxIdeas(n)}>
                  {n}
                </button>
              ))}
            </div>
          </label>
          {error ? <Alert>{error}</Alert> : null}
          <button type="submit" className="btn btn-primary btn-lg" disabled={busy}>
            {busy ? <Spinner /> : <Icon name="compass" />}
            Discover ideas
          </button>
        </form>
        <aside className="card side-card">
          <h3>How it works</h3>
          <Steps
            items={[
              "The analyst picks niches from your profile or your wish.",
              "The Ideator proposes ideas from evidence-backed gaps.",
              "The Skeptic argues against each one.",
              "The survivors are scored and ranked by the verdict engine.",
            ]}
          />
          <p className="small muted">Deep searches that cost more than the budget ask for your approval first.</p>
        </aside>
      </div>
    </div>
  );
}

export function ValidatePage() {
  const navigate = useNavigate();
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function start(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const run = await api.validate(title.trim(), text.trim());
      navigate(`/runs/${run.run_id}`);
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  return (
    <div className="page">
      <PageHeader title="Validate your idea" subtitle="Describe it the way you would to a friend. The more specific, the better the evidence." />
      <div className="split">
        <form className="card form-card" onSubmit={start} aria-label="Validate">
          <label className="field">
            <span>Title</span>
            <input value={title} onChange={(e) => setTitle(e.target.value)} required maxLength={200} placeholder="e.g. Invoice chaser for freelancers" />
          </label>
          <label className="field">
            <span>Your idea, in your words</span>
            <textarea
              value={text}
              onChange={(e) => setText(e.target.value)}
              required
              rows={7}
              maxLength={5000}
              placeholder="Who is it for, what problem does it solve, and how?"
            />
            <span className="hint">{text.length} / 5000</span>
          </label>
          {error ? <Alert>{error}</Alert> : null}
          <button type="submit" className="btn btn-primary btn-lg" disabled={busy}>
            {busy ? <Spinner /> : <Icon name="check" />}
            Get a verdict
          </button>
        </form>
        <aside className="card side-card">
          <h3>What you will get</h3>
          <Steps
            items={[
              "Clarifying questions if something is unclear.",
              "Six scores: demand, competition, differentiation, feasibility, risk, learning.",
              "Links to the evidence behind every score.",
              "GO, PIVOT or NO-GO, and what would make it GO.",
            ]}
          />
        </aside>
      </div>
    </div>
  );
}
