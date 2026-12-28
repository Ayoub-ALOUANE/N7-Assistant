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
  notice?: string;
}

export default function LoginPage({ onLogin, notice }: Props) {
  const [username, setUsername] = useState("");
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

  return (
    <main className="mx-auto max-w-4xl space-y-6 p-4">
      <header className="space-y-1">
        <h1 className="text-2xl font-bold">N7-Assistant</h1>
        <p className="text-sm">Connexion à la démonstration</p>
      </header>

      <p className="rounded border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
        Démonstration uniquement : les comptes et mots de passe ci-dessous sont fictifs.
        N'utilisez jamais de vraies informations personnelles.
      </p>

      {notice && <p role="status" className="rounded bg-indigo-50 p-3 text-indigo-900">{notice}</p>}
      {error && <p role="alert" className="rounded bg-red-100 p-3 text-red-800">{error}</p>}

      <section className="grid gap-4 md:grid-cols-2">
        {DEMO_ACCOUNTS.map((account) => (
          <article key={account.role} className="space-y-2 rounded-xl border p-4">
            <h2 className="font-semibold">{account.title}</h2>
            <p className="text-sm">{account.description}</p>
            <p className="text-sm">
              Identifiant : <code className="rounded bg-gray-100 px-1">{account.username}</code>
              {" · "}
              Mot de passe : <code className="rounded bg-gray-100 px-1">{account.password}</code>
            </p>
            <button
              type="button"
              disabled={busy}
              onClick={() => submit(account.username, account.password)}
              className="rounded bg-indigo-700 px-3 py-1 text-white disabled:opacity-50"
            >
              Entrer dans {account.title.toLowerCase()}
            </button>
          </article>
        ))}
      </section>

      <form
        className="max-w-md space-y-3 rounded-xl border p-4"
        onSubmit={(event) => {
          event.preventDefault();
          submit(username, password);
        }}
      >
        <h2 className="font-semibold">Se connecter manuellement</h2>
        <label className="grid gap-1 text-sm">
          Identifiant
          <input
            value={username}
            autoComplete="username"
            onChange={(event) => setUsername(event.target.value)}
            className="rounded border px-2 py-1"
          />
        </label>
        <label className="grid gap-1 text-sm">
          Mot de passe
          <input
            type="password"
            value={password}
            autoComplete="current-password"
            onChange={(event) => setPassword(event.target.value)}
            className="rounded border px-2 py-1"
          />
        </label>
        <button disabled={busy} className="rounded border px-3 py-1 disabled:opacity-50">
          {busy ? "Connexion…" : "Se connecter"}
        </button>
      </form>
    </main>
  );
}
