import { useRef, useState } from "react";

interface Props {
  onDemoLogin: () => Promise<void>;
  onLogin: (username: string, password: string) => Promise<void>;
  onRegister: (username: string, displayName: string, password: string) => Promise<void>;
  notice?: string;
}

export default function LoginPage({ onDemoLogin, onLogin, onRegister, notice }: Props) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [validatorHint, setValidatorHint] = useState(false);
  const [username, setUsername] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const usernameInputRef = useRef<HTMLInputElement>(null);

  async function submitDemo() {
    setBusy(true);
    setError("");
    try {
      await onDemoLogin();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(false);
    }
  }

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

  function focusValidatorLogin() {
    setMode("login");
    setValidatorHint(true);
    setError("");
    setUsername("");
    setPassword("");
    setTimeout(() => usernameInputRef.current?.focus(), 0);
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-4xl flex-col justify-center gap-6 px-4 py-10">
      <header className="space-y-2 text-center">
        <div className="mx-auto inline-flex items-center gap-2 rounded-full border border-slate-200 bg-white px-4 py-1 text-sm font-semibold text-teal-800">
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
        <article className="panel flex flex-col justify-between gap-4">
          <div className="space-y-1.5">
            <span className="inline-block rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-semibold text-amber-900">
              Démonstration uniquement
            </span>
            <h2 className="text-xl font-bold">Essayer sans compte</h2>
            <p className="text-sm text-slate-600">
              Testez l’assistant et la vérification de vos pièces. Vos données restent temporaires tant que vous ne vous connectez pas.
            </p>
          </div>
          <button
            type="button"
            disabled={busy}
            onClick={submitDemo}
            className="btn primary w-full"
          >
            {busy ? "Connexion…" : "Essayer la démonstration"}
          </button>
        </article>

        <article className="panel flex flex-col justify-between gap-4">
          <div className="space-y-1.5">
            <h2 className="text-xl font-bold">Espace validateur</h2>
            <p className="text-sm text-slate-600">
              Accès réservé au responsable administratif muni de ses identifiants pour examiner, valider ou refuser les dossiers.
            </p>
          </div>
          <button
            type="button"
            disabled={busy}
            onClick={focusValidatorLogin}
            className="btn w-full"
          >
            Accéder à l’espace validateur
          </button>
        </article>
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
            onClick={() => { setMode("register"); setValidatorHint(false); setError(""); }}
            className={`flex-1 rounded-full py-1.5 text-sm font-semibold transition ${
              mode === "register" ? "bg-white text-slate-900 shadow-xs" : "text-slate-600"
            }`}
          >
            Créer un compte
          </button>
        </div>

        {validatorHint && mode === "login" && (
          <p className="rounded-xl border border-slate-200 bg-slate-50 p-2.5 text-xs text-slate-700">
            Saisissez vos identifiants validateur pour ouvrir l’espace de validation.
          </p>
        )}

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
                ref={usernameInputRef}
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
        Usage académique uniquement — n’importez jamais de documents personnels réels.
      </p>
    </main>
  );
}
