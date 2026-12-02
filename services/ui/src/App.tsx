import { useState } from "react";
import { BrowserRouter, Link, Navigate, Route, Routes } from "react-router-dom";
import { auth } from "./api";
import { ComparePage, HistoryPage, IdeaPage, RunPage } from "./pages/Ideas";
import { Login } from "./pages/Login";
import { ProfilePage } from "./pages/Profile";
import { DiscoverPage, ValidatePage } from "./pages/Start";

export function App() {
  const [loggedIn, setLoggedIn] = useState(!!auth.token);
  const logout = () => {
    auth.set(null);
    setLoggedIn(false);
  };
  return (
    <BrowserRouter>
      <header className="top">
        <Link to="/" className="brand">
          Idea Generator · GO / NO-GO
        </Link>
        {loggedIn ? (
          <nav>
            <Link to="/discover">Discover</Link>
            <Link to="/validate">Validate</Link>
            <Link to="/ideas">History</Link>
            <Link to="/profile">Profile</Link>
            <button type="button" className="link" onClick={logout}>
              Log out
            </button>
          </nav>
        ) : null}
      </header>
      <main>
        {loggedIn ? (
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
        ) : (
          <Routes>
            <Route path="*" element={<Login onLogin={() => setLoggedIn(true)} />} />
          </Routes>
        )}
      </main>
    </BrowserRouter>
  );
}

function Home() {
  return (
    <section className="card narrow">
      <h2>Choose your project with evidence</h2>
      <ol>
        <li>
          Fill in your <Link to="/profile">profile</Link>: skills, hours, team, goal.
        </li>
        <li>
          <Link to="/discover">Discover</Link> ideas from real gaps, or <Link to="/validate">validate</Link> your own.
        </li>
        <li>Read the verdict card, challenge a claim, or apply "what would make this GO".</li>
      </ol>
      <p className="muted">
        Verdicts come from a deterministic engine, never from a language model. Every score cites its evidence.
      </p>
    </section>
  );
}
