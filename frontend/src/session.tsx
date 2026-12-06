import { createContext, type FormEvent, type ReactNode, useContext, useEffect, useState } from "react";
import { request, type User } from "./api";
import { PRODUCT, Wordmark } from "./components/brand";

const Session = createContext<{ user: User; signOut: () => void } | undefined>(undefined);

export const useUser = () => useContext(Session)!.user;
export const useSignOut = () => useContext(Session)!.signOut;

export function SignedIn({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>();
  useEffect(() => {
    request<User>("/me").then(setUser).catch(() => setUser(null));
  }, []);
  if (user === undefined) return null;
  if (user === null) return <SignIn onDone={setUser} />;
  const signOut = () => { request("/logout", {}).finally(() => setUser(null)); };
  return <Session.Provider value={{ user, signOut }}>{children}</Session.Provider>;
}

const principles = [
  ["Beat free sale", "A buy is worth only what it adds over selling the same inventory without committing."],
  ["Stay inside the budget", "Every plan is held to the maximum you set."],
  ["Keep a record", "Each decision is written to a ledger that shows if it was altered."],
];

function SignIn({ onDone }: { onDone: (user: User) => void }) {
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent) {
    event.preventDefault();
    setError(undefined);
    setBusy(true);
    try {
      onDone(await request<User>("/login", { name, password }));
    } catch (failure) {
      setError((failure as Error).message);
      setBusy(false);
    }
  }
  return (
    <div className="signin">
      <div className="signin-story">
        <Wordmark />
        <div>
          <h1>Commit to inventory only when it pays.</h1>
          <ul>{principles.map(([title, text]) => <li key={title}><b>{title}</b><span>{text}</span></li>)}</ul>
        </div>
        <small>Prototype on sample data</small>
      </div>
      <main>
        <form onSubmit={submit} className="form">
          <h2>Sign in to {PRODUCT}</h2>
          <label>Name<input required minLength={2} autoComplete="username" autoFocus value={name} onChange={(e) => setName(e.target.value)} /></label>
          <label>Password<input required type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} /></label>
          <button className="button primary" disabled={busy}>Sign in</button>
          {error && <p role="alert" className="bad">{error}</p>}
        </form>
      </main>
    </div>
  );
}
