import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, auth } from "../api";
import { Alert, Icon, Spinner } from "../components/ui";

export function Login({ onLogin }: { onLogin: () => void }) {
  const navigate = useNavigate();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const result = mode === "login" ? await api.login(email, password) : await api.register(email, password);
      auth.set(result.access_token);
      onLogin();
      navigate(mode === "register" ? "/profile" : "/");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth">
      <div className="auth-hero">
        <div className="brand brand-light">
          <span className="brand-mark">GO</span>
          <span className="brand-text">
            <strong>Idea Validator</strong>
            <span>GO / NO-GO with evidence</span>
          </span>
        </div>
        <h1>Pick a project you can defend.</h1>
        <p>Agents read real products, repos and discussions, score your idea on six dimensions, and a rule engine gives the verdict.</p>
        <ul className="auth-points">
          <li>
            <Icon name="compass" /> Ideas from real market gaps
          </li>
          <li>
            <Icon name="link" /> Every score links to its evidence
          </li>
          <li>
            <Icon name="shield" /> The verdict comes from rules, not a language model
          </li>
        </ul>
      </div>
      <div className="auth-panel">
        <form className="auth-form" onSubmit={submit} aria-label={mode === "login" ? "Log in" : "Sign up"}>
          <h2>{mode === "login" ? "Welcome back" : "Create your account"}</h2>
          <p className="muted">{mode === "login" ? "Log in to see your ideas and verdicts." : "It takes a few seconds."}</p>
          <label className="field">
            <span>Email</span>
            <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="email" />
          </label>
          <label className="field">
            <span>Password {mode === "register" ? "(8+ characters)" : ""}</span>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              minLength={mode === "register" ? 8 : 1}
              required
              autoComplete={mode === "login" ? "current-password" : "new-password"}
            />
          </label>
          {error ? <Alert>{error}</Alert> : null}
          <button type="submit" className="btn btn-primary btn-block" disabled={busy}>
            {busy ? <Spinner /> : null}
            {mode === "login" ? "Log in" : "Sign up"}
          </button>
          <button
            type="button"
            className="btn btn-link btn-block"
            onClick={() => {
              setMode(mode === "login" ? "register" : "login");
              setError(null);
            }}
          >
            {mode === "login" ? "No account? Sign up" : "Have an account? Log in"}
          </button>
        </form>
      </div>
    </div>
  );
}
