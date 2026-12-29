import { useState } from "react";

const DEMO_ACCOUNTS = [
  {
    role: "student" as const,
    title: "Espace étudiant",
    description: "Déposer et suivre ses dossiers.",
    username: "etudiant",
    password: "demo1234",
  },
  {
    role: "validator" as const,
    title: "Espace validateur",
    description: "Examiner, valider ou bloquer les dossiers.",
    username: "validateur",
    password: "demo1234",
  },
];

interface Props {
  onLogin: (username: string, password: string) => Promise<void>;
  onRegister: (username: string, displayName: string, password: string) => Promise<void>;
  notice?: string;
}

export default function LoginPage({ onLogin, onRegister, notice }: Props) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [username, setUsername] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(login: string, secret: string) {
    if (!login.trim() || !secret) {
      setError("Identifiant et mot de passe requis.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      await onLogin(login, secret);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(false);
    }
  }

  async function submitRegister() {
    if (!displayName.trim() || !username.trim() || password.length < 6) {
      setError("Nom complet, identifiant (min. 3 caractères) et mot de passe (min. 6 caractères) requis.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      await onRegister(username.trim(), displayName.trim(), password);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-4xl flex-col justify-center gap-6 px-4 py-10">
      <header className="space-y-2 text-center">
        <div className="mx-auto inline-flex items-center gap-2 rounded-full bg-white px-4 py-1 text-sm font-semibold text-teal-800 border border-slate-200">
          N7-Assistant
        </div>
        <h1 className="text-3xl font-extrabold tracking-tight sm:text-4xl">
          Vérifiez votre dossier avant de faire la queue
        </h1>
        <p className="mx-auto max-w-xl text-slate-600">
          Importez vos pièces justificatives, corrigez les éventuelles anomalies et suivez la validation de votre démarche universitaire.
        </p>
      </header>

      {notice && <p role="status" className="rounded-xl border border-teal-200 bg-teal-50 p-3 text-center text-sm text-teal-900">{notice}</p>}
      {error && <p role="alert" className="rounded-xl border border-red-200 bg-red-50 p-3 text-center text-sm text-red-800">{error}</p>}

      <section className="grid gap-4 md:grid-cols-2">
        {DEMO_ACCOUNTS.map((account) => (
          <article key={account.role} className="panel flex flex-col justify-between gap-4">
            <div className="space-y-1.5">
              <h2 className="text-xl font-bold">{account.title}</h2>
              <p className="text-sm text-slate-600">{account.description}</p>
              <p className="pt-1 text-xs text-slate-500">
                Identifiant : <code className="rounded bg-slate-100 px-1.5 py-0.5 text-slate-800">{account.username}</code>
                {" · "}
                Mot de passe : <code className="rounded bg-slate-100 px-1.5 py-0.5 text-slate-800">{account.password}</code>
              </p>
            </div>
            <button
              type="button"
              disabled={busy}
              onClick={() => submit(account.username, account.password)}
              className={`btn w-full ${account.role === "student" ? "primary" : ""}`}
            >
              {busy ? "Connexion…" : `Accéder à l’${account.title.toLowerCase()}`}
            </button>
          </article>
        ))}
      </section>

      <section className="panel mx-auto w-full max-w-md space-y-4">
        <div className="flex gap-2 rounded-full bg-slate-100 p-1">
          <button
            type="button"
            onClick={() => { setMode("login"); setError(""); }}
            className={`flex-1 rounded-full py-1.5 text-sm font-semibold transition ${
              mode === "login" ? "bg-white text-slate-900 shadow-xs" : "text-slate-600"
            }`}
          >
            Se connecter
          </button>
          <button
            type="button"
            onClick={() => { setMode("register"); setError(""); }}
            className={`flex-1 rounded-full py-1.5 text-sm font-semibold transition ${
              mode === "register" ? "bg-white text-slate-900 shadow-xs" : "text-slate-600"
            }`}
          >
            Créer un compte
          </button>
        </div>

        {mode === "login" ? (
          <form
            className="space-y-3"
            onSubmit={(event) => {
              event.preventDefault();
              submit(username, password);
            }}
          >
            <label className="grid gap-1 text-sm font-semibold">
              Identifiant
              <input
                value={username}
                autoComplete="username"
                onChange={(event) => setUsername(event.target.value)}
                className="rounded-xl border border-slate-300 px-3 py-2 font-normal"
              />
            </label>
            <label className="grid gap-1 text-sm font-semibold">
              Mot de passe
              <input
                type="password"
                value={password}
                autoComplete="current-password"
                onChange={(event) => setPassword(event.target.value)}
                className="rounded-xl border border-slate-300 px-3 py-2 font-normal"
              />
            </label>
            <button disabled={busy} className="btn primary w-full">
              {busy ? "Connexion…" : "Se connecter"}
            </button>
          </form>
        ) : (
          <form
            className="space-y-3"
            onSubmit={(event) => {
              event.preventDefault();
              submitRegister();
            }}
          >
            <label className="grid gap-1 text-sm font-semibold">
              Nom complet
              <input
                value={displayName}
                placeholder="Ex. : Salma Idrissi"
                onChange={(event) => setDisplayName(event.target.value)}
                className="rounded-xl border border-slate-300 px-3 py-2 font-normal"
              />
            </label>
            <label className="grid gap-1 text-sm font-semibold">
              Identifiant
              <input
                value={username}
                placeholder="Ex. : salma.idrissi"
                autoComplete="username"
                onChange={(event) => setUsername(event.target.value)}
                className="rounded-xl border border-slate-300 px-3 py-2 font-normal"
              />
            </label>
            <label className="grid gap-1 text-sm font-semibold">
              Mot de passe (min. 6 caractères)
              <input
                type="password"
                value={password}
                autoComplete="new-password"
                onChange={(event) => setPassword(event.target.value)}
                className="rounded-xl border border-slate-300 px-3 py-2 font-normal"
              />
            </label>
            <button disabled={busy} className="btn primary w-full">
              {busy ? "Création…" : "Créer mon compte étudiant"}
            </button>
          </form>
        )}
      </section>

      <p className="text-center text-xs text-slate-500">
        Démonstration académique uniquement — n’importez jamais de documents personnels réels.
      </p>
    </main>
  );
}
