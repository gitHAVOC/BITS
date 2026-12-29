import { useState, type FormEvent } from "react";
import { go, useApp } from "../context";
import { ErrorNote } from "../components/ui";

export function LoginPage() {
  const { api, keys, addKey, removeKey, setActive } = useApp();
  const [busy, setBusy] = useState(false);
  const [username, setUsername] = useState("admin");
  const [password, setPassword] = useState("");
  const [loginError, setLoginError] = useState<string | null>(null);

  async function login(e: FormEvent) {
    e.preventDefault();
    if (busy || !password) return;
    const key = "bits_" + username + "_" + password;
    setBusy(true);
    setLoginError(null);
    try {
      const me = await api.withKey(key).whoami();
      if (me.role !== username || me.name !== username) throw new Error();
      keys.forEach(k => removeKey(k.key));
      addKey({key, name: me.name, role: me.role});
      setActive(key);
      go("changes");
    } catch {
      setLoginError("Unable to sign in. Check the username, password and API connection.");
    } finally {
      setPassword("");
      setBusy(false);
    }
  }

  return (
    <main className="login-screen">
        <h1><img className="bits-emblem" src={import.meta.env.BASE_URL + "bits-pilani.png"} alt="BITS Pilani" /><span>{document.title}</span></h1>
        <form aria-label="Sign in" className="card stack role-login" onSubmit={login}>
          <label htmlFor="username">Username</label>
          <select id="username" autoComplete="username" value={username} disabled={busy}
            onChange={e => {setUsername(e.target.value); setPassword(""); setLoginError(null);}}>
            <option value="admin">admin</option>
            <option value="approver">approver</option>
            <option value="submitter">submitter</option>
          </select>
          <label htmlFor="password">Password</label>
          <input id="password" type="password" autoComplete="current-password" required
            value={password} onChange={e => setPassword(e.target.value)} disabled={busy}/>
          <ErrorNote error={loginError}/>
          <button type="submit" className="primary" disabled={busy || !password}>
            {busy ? "Signing in…" : "Sign in"}
          </button>
        </form>
    </main>
  );
}
