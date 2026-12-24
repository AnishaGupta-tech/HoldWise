import { createContext, type FormEvent, type ReactNode, useContext, useEffect, useState } from "react";
import { request, type User } from "./api";
import { Icon, PRODUCT, Wordmark } from "./components/brand";
import { SignInArt } from "./components/SignInArt";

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

type Role = User["role"];
const roles: [Role, string, string][] = [
  ["viewer", "Viewer", "See every screen. Cannot plan or decide."],
  ["buyer", "Buyer", "Build plans and upload data."],
  ["approver", "Approver", "Everything, plus approve decisions to the ledger."],
];

function SignIn({ onDone }: { onDone: (user: User) => void }) {
  const [mode, setMode] = useState<"in" | "up">("in");
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [role, setRole] = useState<Role>("buyer");
  const [show, setShow] = useState(false);
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);
  const creating = mode === "up";

  function switchTo(next: "in" | "up") {
    setMode(next); setError(undefined); setPassword(""); setConfirm("");
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError(undefined);
    if (creating && password !== confirm) { setError("The two passwords do not match."); return; }
    setBusy(true);
    try {
      onDone(await request<User>(creating ? "/signup" : "/login", creating ? { name: name.trim(), password, role } : { name, password }));
    } catch (failure) {
      setError((failure as Error).message);
      setBusy(false);
    }
  }

  return (
    <main className="signin">
      <section className="signin-story">
        <Wordmark />
        <h2>Decide what inventory to buy before the demand arrives.</h2>
        <SignInArt />
        <dl>
            <div><dt>Plan a budget</dt><dd>See which rooms and seats are worth committing to, and on what contract terms.</dd></div>
            <div><dt>Watch the pace</dt><dd>Compare bookings with the expected range and act before a release date passes.</dd></div>
            <div><dt>Keep the record</dt><dd>Every approval, override and rejection goes into a ledger that detects edits.</dd></div>
        </dl>
      </section>
      <div className="signin-panel"><div className="signin-box">
        <h1>{creating ? "Create your account" : `Sign in to ${PRODUCT}`}</h1>
        <form onSubmit={submit} className="form">
          <label>Name<input required minLength={2} maxLength={80} autoComplete="username" autoFocus value={name}
            placeholder={creating ? "Your name, e.g. Priya Sharma" : ""} onChange={(e) => setName(e.target.value)} /></label>
          <label>Password
            <span className="password">
              <input required type={show ? "text" : "password"} minLength={creating ? 10 : 1} autoComplete={creating ? "new-password" : "current-password"}
                value={password} onChange={(e) => setPassword(e.target.value)} />
              <button type="button" className="icon-button" onClick={() => setShow(!show)} aria-label={show ? "Hide password" : "Show password"}>
                <Icon name={show ? "eyeOff" : "eye"} size={15} />
              </button>
            </span>
            {creating && <small className="hint">At least 10 characters.</small>}
          </label>
          {creating && <label>Confirm password<input required type={show ? "text" : "password"} autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} /></label>}
          {creating && (
            <fieldset className="roles">
              <legend>Role</legend>
              {roles.map(([key, title, text]) => (
                <label key={key} className={role === key ? "on" : undefined}>
                  <input type="radio" name="role" value={key} checked={role === key} onChange={() => setRole(key)} />
                  <span><b>{title}</b><small>{text}</small></span>
                </label>
              ))}
            </fieldset>
          )}
          {!creating && <div className="demo-creds" role="note"><b>Demo sign-in</b><span>Username: <code>approver</code></span><span>Password: <code>HoldWise@2026</code></span></div>}
          {error && <p role="alert" className="form-error"><Icon name="alert" size={15} />{error}</p>}
          <button className="button primary" disabled={busy}>
            {busy ? (creating ? "Creating account…" : "Signing in…") : (creating ? "Create account" : "Sign in")}
          </button>
        </form>
        <p className="signin-switch">
          {creating ? <>Already have an account? <button type="button" onClick={() => switchTo("in")}>Sign in</button></>
            : <>New here? <button type="button" onClick={() => switchTo("up")}>Create an account</button></>}
        </p>
      </div></div>
    </main>
  );
}
