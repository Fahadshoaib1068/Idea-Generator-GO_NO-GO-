import { useEffect, useState } from "react";
import { api, ApiError } from "../api";
import { Alert, PageHeader } from "../components/ui";
import type { Compute, Goal, Profile } from "../types";

const EMPTY: Profile = {
  skills: [],
  hours_per_week: 10,
  weeks_available: 12,
  team_size: 1,
  compute: "laptop",
  goal: "portfolio",
  interests: [],
};

const list = (text: string) =>
  text
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);

export function ProfilePage() {
  const [profile, setProfile] = useState<Profile>(EMPTY);
  const [skills, setSkills] = useState("");
  const [interests, setInterests] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .getProfile()
      .then((p) => {
        setProfile(p);
        setSkills(p.skills.join(", "));
        setInterests(p.interests.join(", "));
      })
      .catch((e: ApiError) => {
        if (e.status !== 404) setError(e.message);
      });
  }, []);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      const body: Profile = {
        skills: list(skills),
        interests: list(interests),
        hours_per_week: profile.hours_per_week,
        weeks_available: profile.weeks_available,
        team_size: profile.team_size,
        compute: profile.compute,
        goal: profile.goal,
      };
      setProfile(await api.putProfile(body));
      setMessage("Profile saved. New recommendations and verdicts use it.");
    } catch (err) {
      setError((err as Error).message);
    }
  }

  const set = (patch: Partial<Profile>) => setProfile({ ...profile, ...patch });
  const total = profile.hours_per_week * profile.weeks_available * profile.team_size;
  return (
    <div className="page">
      <PageHeader title="Your profile" subtitle="Feasibility and the verdict weights depend on it. Update it whenever your plans change." />
    <form className="card form-card narrow" onSubmit={save} aria-label="Profile">
      <label className="field">
        Skills (comma separated)
        <input value={skills} onChange={(e) => setSkills(e.target.value)} placeholder="python, react" />
      </label>
      <label className="field">
        Interests (comma separated)
        <input value={interests} onChange={(e) => setInterests(e.target.value)} placeholder="education, fintech" />
      </label>
      <div className="row">
        <label className="field">
          Hours per week
          <input
            type="number"
            min={1}
            max={168}
            value={profile.hours_per_week}
            onChange={(e) => set({ hours_per_week: Number(e.target.value) })}
          />
        </label>
        <label className="field">
          Weeks
          <input
            type="number"
            min={1}
            max={52}
            value={profile.weeks_available}
            onChange={(e) => set({ weeks_available: Number(e.target.value) })}
          />
        </label>
        <label className="field">
          Team size
          <input
            type="number"
            min={1}
            max={10}
            value={profile.team_size}
            onChange={(e) => set({ team_size: Number(e.target.value) })}
          />
        </label>
      </div>
      <div className="row">
        <label className="field">
          Goal
          <select value={profile.goal} onChange={(e) => set({ goal: e.target.value as Goal })}>
            <option value="startup">Startup</option>
            <option value="portfolio">Portfolio</option>
            <option value="course_project">Course project</option>
          </select>
        </label>
        <label className="field">
          Compute
          <select value={profile.compute} onChange={(e) => set({ compute: e.target.value as Compute })}>
            <option value="laptop">Laptop</option>
            <option value="free_gpu">Free GPU</option>
            <option value="paid">Paid</option>
          </select>
        </label>
      </div>
      <div className="budget"><span className="stat-label">Total time budget</span><span className="stat-value big">{total} h</span><span className="small muted">{profile.hours_per_week} h × {profile.weeks_available} weeks × {profile.team_size} {profile.team_size === 1 ? "person" : "people"}</span></div>
      {error ? <Alert>{error}</Alert> : null}
      {message ? <Alert tone="success">{message}</Alert> : null}
      <button type="submit" className="btn btn-primary btn-lg">Save profile</button>
    </form>
    </div>
  );
}
