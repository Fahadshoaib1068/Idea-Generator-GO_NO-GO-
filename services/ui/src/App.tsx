import { useEffect, useState } from "react";
import { BrowserRouter, Link, Navigate, NavLink, Route, Routes } from "react-router-dom";
import { api, auth } from "./api";
import { EmptyState, Icon, PageHeader, Skeleton, VerdictBadge } from "./components/ui";
import { ComparePage, HistoryPage, IdeaPage, RunPage } from "./pages/Ideas";
import { Login } from "./pages/Login";
import { ProfilePage } from "./pages/Profile";
import { DiscoverPage, ValidatePage } from "./pages/Start";
import type { IdeaSummary } from "./types";

const NAV = [
  { to: "/", label: "Home", icon: "home", end: true },
  { to: "/discover", label: "Discover", icon: "compass" },
  { to: "/validate", label: "Validate", icon: "check" },
  { to: "/ideas", label: "History", icon: "history" },
  { to: "/profile", label: "Profile", icon: "user" },
];

function Brand() {
  return (
    <Link to="/" className="brand">
      <span className="brand-mark">GO</span>
      <span className="brand-text">
        <strong>Idea Validator</strong>
        <span>GO / NO-GO with evidence</span>
      </span>
    </Link>
  );
}

export function App() {
  const [loggedIn, setLoggedIn] = useState(!!auth.token);
  const logout = () => {
    auth.set(null);
    setLoggedIn(false);
  };
  return (
    <BrowserRouter>
      {loggedIn ? (
        <div className="shell">
          <aside className="sidebar">
            <Brand />
            <nav className="nav">
              {NAV.map((n) => (
                <NavLink key={n.to} to={n.to} end={n.end} className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}>
                  <Icon name={n.icon} />
                  <span>{n.label}</span>
                </NavLink>
              ))}
            </nav>
            <button type="button" className="nav-item nav-logout" onClick={logout}>
              <Icon name="logout" />
              <span>Log out</span>
            </button>
          </aside>
          <main className="content">
            <Routes>
              <Route path="/" element={<Home />} />
              <Route path="/profile" element={<ProfilePage />} />
              <Route path="/discover" element={<DiscoverPage />} />
              <Route path="/validate" element={<ValidatePage />} />
              <Route path="/runs/:runId" element={<RunPage />} />
              <Route path="/ideas" element={<HistoryPage />} />
              <Route path="/ideas/:ideaId" element={<IdeaPage />} />
              <Route path="/compare/:a/:b" element={<ComparePage />} />
              <Route path="*" element={<Navigate to="/" />} />
            </Routes>
          </main>
        </div>
      ) : (
        <Routes>
          <Route path="*" element={<Login onLogin={() => setLoggedIn(true)} />} />
        </Routes>
      )}
    </BrowserRouter>
  );
}

function Home() {
  const [ideas, setIdeas] = useState<IdeaSummary[] | null>(null);
  useEffect(() => {
    api.ideas().then(setIdeas).catch(() => setIdeas([]));
  }, []);
  const counts = (ideas ?? []).reduce<Record<string, number>>((acc, i) => {
    const k = i.latest_verdict ?? "none";
    acc[k] = (acc[k] ?? 0) + 1;
    return acc;
  }, {});
  return (
    <div className="page">
      <PageHeader
        title="Choose your project with evidence"
        subtitle="Find ideas in real market gaps, or test your own. Every score cites its sources, and a rule engine (never a language model) decides the verdict."
      />
      <div className="action-grid">
        <Link to="/discover" className="action-card">
          <div className="action-icon a-indigo">
            <Icon name="compass" size={22} />
          </div>
          <h3>Discover ideas</h3>
          <p>Agents scan niches, propose ideas from real gaps, argue against them, and rank the survivors.</p>
          <span className="action-link">
            Start discovering <Icon name="arrow" size={16} />
          </span>
        </Link>
        <Link to="/validate" className="action-card">
          <div className="action-icon a-green">
            <Icon name="check" size={22} />
          </div>
          <h3>Validate your idea</h3>
          <p>Describe your idea in your own words. Get a GO, PIVOT or NO-GO with six scored dimensions.</p>
          <span className="action-link">
            Get a verdict <Icon name="arrow" size={16} />
          </span>
        </Link>
        <Link to="/profile" className="action-card">
          <div className="action-icon a-amber">
            <Icon name="user" size={22} />
          </div>
          <h3>Tune your profile</h3>
          <p>Your skills, hours, team and goal change feasibility and the weights behind every verdict.</p>
          <span className="action-link">
            Edit profile <Icon name="arrow" size={16} />
          </span>
        </Link>
      </div>

      <div className="stats-row">
        <div className="stat-card">
          <span className="stat-label">Ideas</span>
          <span className="stat-value big">{ideas?.length ?? "–"}</span>
        </div>
        <div className="stat-card">
          <span className="stat-label">GO</span>
          <span className="stat-value big c-go">{counts.GO ?? 0}</span>
        </div>
        <div className="stat-card">
          <span className="stat-label">PIVOT</span>
          <span className="stat-value big c-pivot">{counts.PIVOT ?? 0}</span>
        </div>
        <div className="stat-card">
          <span className="stat-label">NO-GO</span>
          <span className="stat-value big c-nogo">{counts["NO-GO"] ?? 0}</span>
        </div>
      </div>

      <section className="card">
        <div className="card-head">
          <h3>Recent ideas</h3>
          <Link to="/ideas" className="btn btn-ghost btn-sm">
            View all
          </Link>
        </div>
        {ideas === null ? (
          <Skeleton lines={3} />
        ) : ideas.length === 0 ? (
          <EmptyState title="No ideas yet" icon="spark">
            Run <Link to="/discover">Discover</Link> or <Link to="/validate">validate</Link> your first idea.
          </EmptyState>
        ) : (
          <ul className="list">
            {ideas.slice(0, 5).map((i) => (
              <li key={i.idea_id}>
                <Link to={`/ideas/${i.idea_id}`} className="list-item">
                  <span className="list-title">{i.title}</span>
                  <span className="muted small">
                    {i.source} · v{i.latest_version}
                  </span>
                  <VerdictBadge verdict={i.latest_verdict} small />
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
