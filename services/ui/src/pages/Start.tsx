import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";

export function DiscoverPage() {
  const navigate = useNavigate();
  const [niche, setNiche] = useState("");
  const [maxIdeas, setMaxIdeas] = useState(3);
  const [error, setError] = useState<string | null>(null);

  async function start(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      const run = await api.discover(niche.trim() || null, maxIdeas);
      navigate(`/runs/${run.run_id}`);
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <form className="card narrow" onSubmit={start} aria-label="Discover">
      <h2>Discover ideas</h2>
      <p className="muted">
        The analyst picks niches from your profile (or your wish), the Ideator proposes ideas from real gaps, the
        Skeptic argues against them, and the survivors are validated.
      </p>
      <label>
        Niche (optional)
        <input value={niche} onChange={(e) => setNiche(e.target.value)} placeholder="e.g. freelance invoicing" />
      </label>
      <label>
        How many ideas
        <input type="number" min={1} max={10} value={maxIdeas} onChange={(e) => setMaxIdeas(Number(e.target.value))} />
      </label>
      {error ? <p className="error">{error}</p> : null}
      <button type="submit">Discover</button>
    </form>
  );
}

export function ValidatePage() {
  const navigate = useNavigate();
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function start(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      const run = await api.validate(title.trim(), text.trim());
      navigate(`/runs/${run.run_id}`);
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <form className="card narrow" onSubmit={start} aria-label="Validate">
      <h2>Validate your idea</h2>
      <label>
        Title
        <input value={title} onChange={(e) => setTitle(e.target.value)} required maxLength={200} />
      </label>
      <label>
        Your idea, in your words
        <textarea value={text} onChange={(e) => setText(e.target.value)} required rows={6} maxLength={5000} />
      </label>
      {error ? <p className="error">{error}</p> : null}
      <button type="submit">Get a verdict</button>
    </form>
  );
}
