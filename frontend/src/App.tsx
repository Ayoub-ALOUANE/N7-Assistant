import { useEffect, useState } from "react";

import { api, setAuthToken, setUnauthorizedHandler } from "./api";
import { readSession, saveSession, type Session } from "./auth";
import Avatar from "./components/Avatar";
import Chat, { type Message } from "./components/Chat";
import Checklist, { statusLabels } from "./components/Checklist";
import DocumentViewer, { type LoadedDocument } from "./components/DocumentViewer";
import LoginPage from "./components/LoginPage";
import StepProgress, { type StudentStep } from "./components/StepProgress";
import StudentTracking from "./components/StudentTracking";
import ValidatorWorkspace from "./components/ValidatorWorkspace";
import { blockedDataMessage, modificationLockMessage } from "./reportStatus";
import { useSpeech, type AvatarState } from "./hooks/useSpeech";
import type { Application, Procedure, Report, User } from "./types";

const STATUS = { idle: "Disponible", listening: "Je vous écoute", thinking: "Un instant…", speaking: "Je vous réponds" };

export default function App() {
  const [session, setSession] = useState<Session | null>(() => {
    const saved = readSession();
    setAuthToken(saved?.token ?? null);
    return saved;
  });
  const [notice, setNotice] = useState("");

  useEffect(() => {
    setUnauthorizedHandler(() => {
      saveSession(null);
      setAuthToken(null);
      setSession(null);
      setNotice("Votre session a expiré ou n'est plus valide. Veuillez vous reconnecter.");
    });
    return () => setUnauthorizedHandler(null);
  }, []);

  useEffect(() => {
    if (!session) return;
    let active = true;
    api.me().then((freshUser) => {
      if (!active) return;
      setSession((current) => {
        if (!current) return current;
        const next = { ...current, user: freshUser };
        saveSession(next);
        return next;
      });
    }).catch(() => {
      // A 401 is handled by the global unauthorized handler; network errors keep the session.
    });
    return () => { active = false; };
  }, []);

  async function demoLogin() {
    const result = await api.demoLogin();
    const next: Session = { token: result.token, user: result.user };
    setAuthToken(next.token);
    saveSession(next);
    setSession(next);
    setNotice("");
  }

  async function login(username: string, password: string) {
    const demoToken = session?.user.is_demo ? session.token : undefined;
    const result = await api.login(username, password, demoToken);
    const next: Session = { token: result.token, user: result.user };
    setAuthToken(next.token);
    saveSession(next);
    setSession(next);
    setNotice("");
  }

  async function register(username: string, displayName: string, password: string) {
    const demoToken = session?.user.is_demo ? session.token : undefined;
    const result = await api.register(username, displayName, password, demoToken);
    const next: Session = { token: result.token, user: result.user };
    setAuthToken(next.token);
    saveSession(next);
    setSession(next);
    setNotice("");
  }

  async function logout() {
    try {
      await api.logout();
    } catch {
      // The local session is cleared even if the demo server is unreachable.
    }
    saveSession(null);
    setAuthToken(null);
    setSession(null);
    setNotice("");
  }

  if (!session) return <LoginPage onDemoLogin={demoLogin} onLogin={login} onRegister={register} notice={notice} />;
  return (
    <Workspace
      key={`${session.user.username}-${session.user.is_demo ? "demo" : "real"}`}
      user={session.user}
      onLogout={logout}
      onConvertLogin={login}
      onConvertRegister={register}
    />
  );
}

function Workspace({
  user,
  onLogout,
  onConvertLogin,
  onConvertRegister,
}: {
  user: User;
  onLogout: () => void;
  onConvertLogin: (username: string, password: string) => Promise<void>;
  onConvertRegister: (username: string, displayName: string, password: string) => Promise<void>;
}) {
  const isStudent = user.role === "student";
  const isDemo = Boolean(user.is_demo);
  const [studentView, setStudentView] = useState<"prepare" | "tracking">("tracking");
  const [step, setStep] = useState<StudentStep>(1);
  const [assistantOpen, setAssistantOpen] = useState(false);
  const [authPromptOpen, setAuthPromptOpen] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [applications, setApplications] = useState<Application[]>([]);
  const [procedures, setProcedures] = useState<Procedure[]>([]);
  const [procedureId, setProcedureId] = useState("");
  const [applicationId, setApplicationId] = useState("");
  const [documents, setDocuments] = useState<LoadedDocument[]>([]);
  const [report, setReport] = useState<Report>();
  const [messages, setMessages] = useState<Message[]>([]);
  const [error, setError] = useState("");
  const [deletingId, setDeletingId] = useState("");
  const [avatar, setAvatar] = useState<AvatarState>("idle");
  const speech = useSpeech(setAvatar, (e) => fail(e));

  const fail = (cause: unknown) => {
    setError(cause instanceof Error ? cause.message : String(cause));
    setAvatar("idle");
  };
  const say = (text: string, source?: string) => {
    setMessages((list) => [...list, { from: "assistant", text, source }]);
    speech.speak(text);
  };

  useEffect(() => {
    api.procedures().then(setProcedures).catch(fail);
    if (isStudent) {
      api.applications().then((items) => {
        setApplications(items);
        if (items.length === 0) setStudentView("prepare");
      }).catch(fail);
    }
  }, [isStudent]);

  const refreshApplications = () => {
    if (!isStudent) return Promise.resolve();
    return api.applications().then(setApplications).catch(fail);
  };

  useEffect(() => {
    let active = true;
    if (isStudent && applicationId) {
      api.report(applicationId).then((result) => { if (active) setReport(result); })
        .catch((cause) => { if (active) fail(cause); });
    }
    return () => { active = false; };
  }, [isStudent, applicationId]);

  async function start(id: string) {
    const existing = applications.find((item) => item.procedure_id === id);
    if (existing) {
      await editApplication(existing.id);
      return;
    }
    try {
      setError("");
      const application = await api.createApplication(id);
      await refreshApplications();
      setProcedureId(id);
      setApplicationId(application.id);
      setDocuments([]);
      setMessages([]);
      setReport(await api.report(application.id));
      setStep(2);
      say("Bonjour ! Veuillez importer vos documents.");
    } catch (cause) {
      fail(cause);
    }
  }

  function clearApplication() {
    documents.forEach((document) => {
      if (document.url) URL.revokeObjectURL(document.url);
    });
    setApplicationId("");
    setProcedureId("");
    setDocuments([]);
    setMessages([]);
    setReport(undefined);
  }

  function newApplication() {
    clearApplication();
    setError("");
    setStep(1);
    setStudentView("prepare");
  }

  async function editApplication(id: string) {
    try {
      setError("");
      const [application, currentReport] = await Promise.all([
        api.application(id), api.report(id),
      ]);
      const lockMessage = modificationLockMessage(currentReport);
      if (lockMessage) {
        setError(lockMessage);
        return;
      }
      clearApplication();
      setProcedureId(application.procedure_id);
      setApplicationId(application.id);
      setDocuments(application.documents.map((result) => ({ result, url: null })));
      setMessages([]);
      setReport(currentReport);
      setStep(application.documents.length > 0 ? 3 : 2);
      setStudentView("prepare");
    } catch (cause) {
      fail(cause);
    }
  }

  async function removeApplication(id: string): Promise<boolean> {
    if (!window.confirm("Supprimer définitivement ce dossier ? Cette action est irréversible.")) {
      return false;
    }
    setDeletingId(id);
    setError("");
    try {
      await api.deleteApplication(id);
      setApplications((items) => items.filter((item) => item.id !== id));
      if (id === applicationId) clearApplication();
      return true;
    } catch (cause) {
      fail(cause);
      return false;
    } finally {
      setDeletingId("");
    }
  }

  async function upload(files: FileList) {
    setError("");
    setUploading(true);
    setAvatar("thinking");
    const failures: string[] = [];
    for (const file of Array.from(files)) {
      try {
        const result = await api.upload(applicationId, file);
        const type = file.type || "text/plain";
        const url = URL.createObjectURL(new Blob([file], { type: `${type};charset=utf-8` }));
        setDocuments((list) => [
          ...list.filter(
            (d) => result.document_type === "UNKNOWN" || d.result.document_type !== result.document_type,
          ),
          { result, url, file },
        ]);
      } catch (cause) {
        failures.push(`${file.name} : ${cause instanceof Error ? cause.message : String(cause)}`);
      }
    }
    setUploading(false);
    try {
      const next = await api.report(applicationId);
      setReport(next);
      if (failures.length) {
        setError(failures.join(" "));
        setAvatar("idle");
      } else {
        say(next.issues.length ? next.issues.map((i) => i.message).join(" ")
          : "Votre dossier est complet, prêt pour validation.");
      }
    } catch (cause) {
      fail(cause);
    }
  }

  async function reclassify(doc: LoadedDocument, chosenType: string) {
    if (!doc.file) return;
    try {
      setError("");
      setAvatar("thinking");
      const result = await api.upload(applicationId, doc.file, chosenType);
      setDocuments((list) =>
        list.map((d) =>
          d.result.document_id === doc.result.document_id ? { ...d, result } : d,
        ),
      );
      const next = await api.report(applicationId);
      setReport(next);
      setAvatar("idle");
    } catch (cause) {
      fail(cause);
    }
  }

  async function saveFields(documentId: string, fields: Record<string, string>) {
    try {
      setError("");
      const updated = await api.updateDocumentFields(applicationId, documentId, fields);
      setDocuments((list) =>
        list.map((d) =>
          d.result.document_id === documentId ? { ...d, result: updated.document } : d,
        ),
      );
      setReport(updated.report);
    } catch (cause) {
      fail(cause);
    }
  }

  async function ask(question: string) {
    try {
      setError("");
      setAvatar("thinking");
      setMessages((list) => [
        ...list,
        { from: "user", text: question },
        { from: "assistant", text: "…" },
      ]);
      const reply = await api.chatStream(procedureId, applicationId, question, (partial) => {
        setMessages((list) => {
          const updated = [...list];
          updated[updated.length - 1] = { from: "assistant", text: partial };
          return updated;
        });
      });
      const source = reply.citations.map((c) => `${c.source} § ${c.section}`).join(", ");
      setMessages((list) => {
        const updated = [...list];
        updated[updated.length - 1] = { from: "assistant", text: reply.answer, source };
        return updated;
      });
      setAvatar("idle");
      void speech.speak(reply.answer);
    } catch (cause) {
      fail(cause);
    }
  }

  async function saveForm(values: Record<string, string | null>) {
    if (Object.keys(values).length === 0) return;
    try {
      setError("");
      await api.updateForm(applicationId, values);
      setReport(await api.report(applicationId));
    } catch (cause) {
      fail(cause);
    }
  }

  async function removeDocument(documentId: string) {
    try {
      setError("");
      await api.removeDocument(applicationId, documentId);
      setDocuments((list) => {
        const removed = list.find((item) => item.result.document_id === documentId);
        if (removed?.url) URL.revokeObjectURL(removed.url);
        return list.filter((item) => item.result.document_id !== documentId);
      });
      setReport(await api.report(applicationId));
    } catch (cause) {
      fail(cause);
    }
  }

  const lockMessage = report ? modificationLockMessage(report) : null;
  const blockedNotice = report ? blockedDataMessage(report) : null;
  const statusNotice = lockMessage ?? blockedNotice;
  const canModify = lockMessage === null;
  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-20 border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-2.5 px-4 py-3">
          <span className="mr-auto text-xl font-extrabold tracking-tight">N7-Assistant</span>
          {isStudent && (
            <nav aria-label="Navigation étudiant" className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                className={`btn text-sm ${studentView === "tracking" ? "primary" : ""}`}
                aria-pressed={studentView === "tracking"}
                onClick={() => setStudentView("tracking")}
              >
                Mes dossiers
              </button>
              <button type="button" className="btn text-sm" onClick={newApplication}>
                Nouveau dossier
              </button>
              <button
                type="button"
                className={`btn text-sm ${assistantOpen ? "accent" : ""}`}
                aria-expanded={assistantOpen}
                onClick={() => setAssistantOpen((open) => !open)}
              >
                {assistantOpen ? "Fermer l’assistant" : "Assistant"}
              </button>
            </nav>
          )}
          <span className="rounded-full bg-slate-100 px-3 py-1 text-xs font-semibold text-slate-700">
            {isDemo ? "Démonstration uniquement" : isStudent ? "Étudiant" : "Validateur"} · {user.display_name}
          </span>
          <button type="button" className="btn text-sm" onClick={onLogout}>
            {isDemo ? "Quitter la démo" : "Se déconnecter"}
          </button>
        </div>
      </header>

      <main className="mx-auto max-w-6xl p-4 sm:p-6">
        {isDemo && (
          <div className="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-300 bg-amber-50 px-4 py-2.5 text-sm text-amber-950">
            <span>
              <strong>Mode démonstration uniquement :</strong> vos données ne sont pas enregistrées en base de données. Si vous quittez sans vous connecter, elles disparaîtront.
            </span>
            <button
              type="button"
              onClick={() => setAuthPromptOpen(true)}
              className="btn accent px-3 py-1 text-xs"
            >
              Se connecter pour sauvegarder
            </button>
          </div>
        )}
        {error && <p role="alert" className="mb-4 rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-900">{error}</p>}

        {!isStudent && <ValidatorWorkspace procedures={procedures} />}
        {isStudent && (
          <div className={assistantOpen ? "grid items-start gap-5 lg:grid-cols-[minmax(0,7fr)_minmax(0,4fr)]" : "mx-auto max-w-3xl"}>
            <div className="min-w-0">
              {studentView === "tracking" && (
                <StudentTracking
                  ids={applications.map((a) => a.id)}
                  procedures={procedures}
                  onStartNew={newApplication}
                  onEdit={editApplication}
                  onDelete={removeApplication}
                />
              )}
              {studentView === "prepare" && (
                <div className="space-y-5">
                  <StepProgress
                    current={step}
                    maxReached={applicationId ? (documents.length > 0 ? 5 : 2) : 1}
                    onSelect={(s) => {
                      if (s === 5) setStudentView("tracking");
                      else setStep(s);
                    }}
                  />

                  <div className="space-y-4">
                    {step === 1 && (
                      <section className="panel space-y-4">
                        <div className="space-y-1">
                          <h1 className="text-2xl font-extrabold">1. Choisissez votre démarche</h1>
                          <p className="text-sm text-slate-600">
                            Sélectionnez la procédure administrative pour afficher la liste des pièces demandées.
                          </p>
                        </div>
                        {procedures.length === 0 ? (
                          <p className="text-sm text-slate-500">Chargement des démarches…</p>
                        ) : (
                          <div className="grid gap-3 sm:grid-cols-2">
                            {procedures.map((p) => {
                              const existing = applications.find((a) => a.procedure_id === p.id);
                              return (
                                <button
                                  key={p.id}
                                  type="button"
                                  onClick={() => start(p.id)}
                                  className={`rounded-2xl border p-4 text-left transition ${
                                    procedureId === p.id
                                      ? "border-teal-700 bg-teal-50"
                                      : "border-slate-200 bg-white hover:border-teal-600"
                                  }`}
                                >
                                  <div className="flex items-start justify-between gap-2">
                                    <span className="block font-bold text-slate-900">{p.title}</span>
                                    {existing && (
                                      <span className="shrink-0 rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-700">
                                        {statusLabels[existing.status]}
                                      </span>
                                    )}
                                  </div>
                                  <span className="mt-1 block text-xs font-semibold text-teal-700">
                                    {existing ? "Ouvrir mon dossier existant" : "Commencer cette démarche"}
                                  </span>
                                </button>
                              );
                            })}
                          </div>
                        )}
                      </section>
                    )}

                    {step === 2 && (
                      <section className="panel space-y-4">
                        <div className="space-y-1">
                          <h1 className="text-2xl font-extrabold">2. Ajoutez vos documents</h1>
                          <p className="text-sm text-slate-600">
                            Importez vos pièces ou prenez une photo nette avec votre caméra.
                          </p>
                        </div>
                        {report && (
                          <ul className="grid gap-2 sm:grid-cols-2">
                            {report.checklist.map((item) => (
                              <li
                                key={item.document_type}
                                className={`flex items-center gap-2 rounded-xl border px-3 py-2 text-sm ${
                                  item.provided
                                    ? "border-teal-200 bg-teal-50 text-teal-900"
                                    : "border-slate-200 bg-slate-50 text-slate-700"
                                }`}
                              >
                                <span>{item.provided ? "✅" : "⬜"}</span>
                                <span className="font-semibold">{item.label}</span>
                              </li>
                            ))}
                          </ul>
                        )}
                        {canModify && (
                          <div className="space-y-2">
                            <label className="block cursor-pointer rounded-2xl border-2 border-dashed border-teal-700 bg-teal-50/40 p-5 text-center hover:bg-teal-50">
                              <span className="block font-bold text-teal-900">
                                {uploading ? "Analyse des documents en cours…" : "Importer ou photographier vos pièces"}
                              </span>
                              <span className="mt-1 block text-xs text-slate-600">
                                Formats acceptés : PDF, PNG, JPG, TXT
                              </span>
                              <input
                                key={applicationId}
                                type="file"
                                multiple
                                accept=".txt,.pdf,.png,.jpg,.jpeg"
                                capture="environment"
                                disabled={uploading}
                                className="sr-only"
                                onChange={(e) => e.target.files && upload(e.target.files)}
                              />
                            </label>
                          </div>
                        )}
                        {documents.length > 0 && (
                          <p className="text-sm font-semibold text-teal-800">
                            {documents.length} document{documents.length > 1 ? "s" : ""} importé{documents.length > 1 ? "s" : ""}.
                          </p>
                        )}
                        <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
                          <button type="button" className="btn" onClick={() => setStep(1)}>
                            Retour
                          </button>
                          <button
                            type="button"
                            disabled={documents.length === 0 || uploading}
                            className="btn primary"
                            onClick={() => setStep(3)}
                          >
                            Vérifier mon dossier
                          </button>
                        </div>
                      </section>
                    )}

                    {step === 3 && (
                      <section className="panel space-y-4">
                        <div className="space-y-1">
                          <h1 className="text-2xl font-extrabold">3. Vérifiez et corrigez</h1>
                          <p className="text-sm text-slate-600">
                            Contrôlez les informations lues sur vos pièces et corrigez si besoin.
                          </p>
                        </div>
                        {statusNotice && (
                          <p className="rounded-xl border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
                            {statusNotice}
                          </p>
                        )}
                        {report && report.issues.length > 0 && (
                          <ul className="space-y-1.5 rounded-xl border border-amber-200 bg-amber-50/70 p-3 text-sm">
                            {report.issues.map((issue, i) => (
                              <li key={i} className={issue.severity === "error" ? "font-semibold text-red-800" : "text-amber-900"}>
                                • {issue.message}
                              </li>
                            ))}
                          </ul>
                        )}
                        <DocumentViewer
                          documents={documents}
                          issues={report?.issues ?? []}
                          onChangeType={canModify ? reclassify : undefined}
                          onSaveFields={canModify ? saveFields : undefined}
                          onRemove={canModify ? removeDocument : undefined}
                          hideRawOcr={true}
                        />
                        <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
                          <button type="button" className="btn" onClick={() => setStep(2)}>
                            Retour aux documents
                          </button>
                          <button type="button" className="btn primary" onClick={() => setStep(4)}>
                            Préparer l’envoi
                          </button>
                        </div>
                      </section>
                    )}

                    {step === 4 && report && (
                      <section className="panel space-y-4">
                        <div className="space-y-1">
                          <h1 className="text-2xl font-extrabold">4. Récapitulatif avant envoi</h1>
                          <p className="text-sm text-slate-600">
                            Vérifiez votre formulaire prérempli puis passez au suivi pour suivre la validation.
                          </p>
                        </div>
                        <Checklist
                          report={report}
                          applicationId={applicationId}
                          onSaveForm={canModify ? saveForm : undefined}
                        />
                        <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
                          <div className="flex flex-wrap gap-2">
                            <button type="button" className="btn" onClick={() => setStep(3)}>
                              Retour
                            </button>
                            <button
                              type="button"
                              disabled={deletingId === applicationId}
                              onClick={() => removeApplication(applicationId)}
                              className="btn border-red-300 text-red-700"
                            >
                              {deletingId === applicationId ? "Suppression…" : "Supprimer mes données"}
                            </button>
                          </div>
                          <button
                            type="button"
                            className="btn primary"
                            onClick={() => {
                              if (isDemo) setAuthPromptOpen(true);
                              else setStudentView("tracking");
                            }}
                          >
                            {isDemo ? "Se connecter pour envoyer" : "Terminer et suivre mon dossier"}
                          </button>
                        </div>
                      </section>
                    )}
                  </div>
                </div>
              )}
            </div>

            {assistantOpen && (
              <aside
                aria-label="Assistant N7"
                className="panel space-y-3 lg:sticky lg:top-20"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-bold text-slate-900">Assistant N7</span>
                  <div className="flex items-center gap-2">
                    <button type="button" onClick={speech.toggleMute} className="btn px-3 py-1 text-xs">
                      {speech.muted ? "Activer le son" : "Couper le son"}
                    </button>
                    <button
                      type="button"
                      aria-label="Fermer l’assistant"
                      onClick={() => setAssistantOpen(false)}
                      className="btn px-2.5 py-1 text-xs"
                    >
                      ✕
                    </button>
                  </div>
                </div>
                <div className="stage mx-auto max-w-[240px]">
                  <Avatar state={avatar} mouth={speech.mouth} cue={speech.cue} />
                </div>
                <p aria-live="polite" className="text-center text-sm font-semibold">{STATUS[avatar]}</p>
                {procedureId ? (
                  <Chat
                    messages={messages}
                    onAsk={ask}
                    listening={avatar === "listening"}
                    micLevel={speech.micLevel}
                    onListen={() => speech.listen(ask)}
                  />
                ) : (
                  <p className="rounded-xl bg-slate-50 p-3 text-center text-sm text-slate-600">
                    Démarrez ou ouvrez un dossier pour poser vos questions à l’assistant.
                  </p>
                )}
              </aside>
            )}
          </div>
        )}
      </main>
      {isDemo && authPromptOpen && (
        <DemoConvertModal
          onClose={() => setAuthPromptOpen(false)}
          onLogin={onConvertLogin}
          onRegister={onConvertRegister}
        />
      )}
    </div>
  );
}

function DemoConvertModal({
  onClose,
  onLogin,
  onRegister,
}: {
  onClose: () => void;
  onLogin: (username: string, password: string) => Promise<void>;
  onRegister: (username: string, displayName: string, password: string) => Promise<void>;
}) {
  const [mode, setMode] = useState<"register" | "login">("register");
  const [username, setUsername] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      if (mode === "register") {
        if (!displayName.trim() || !username.trim() || password.length < 6) {
          throw new Error("Nom complet, identifiant (min. 3 caractères) et mot de passe (min. 6 caractères) requis.");
        }
        await onRegister(username.trim(), displayName.trim(), password);
      } else {
        if (!username.trim() || !password) {
          throw new Error("Identifiant et mot de passe requis.");
        }
        await onLogin(username.trim(), password);
      }
      onClose();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div role="dialog" aria-modal="true" className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
      <div className="panel w-full max-w-md space-y-4">
        <div className="flex items-start justify-between gap-2">
          <div>
            <h2 className="text-xl font-extrabold">Enregistrer votre dossier</h2>
            <p className="text-xs text-slate-600">
              Votre dossier de démonstration sera transféré vers votre compte personnel.
            </p>
          </div>
          <button type="button" onClick={onClose} className="btn px-2.5 py-1 text-xs">✕</button>
        </div>
        <div className="flex gap-2 rounded-full bg-slate-100 p-1">
          <button
            type="button"
            onClick={() => { setMode("register"); setError(""); }}
            className={`flex-1 rounded-full py-1.5 text-sm font-semibold ${mode === "register" ? "bg-white shadow-xs" : "text-slate-600"}`}
          >
            Créer un compte
          </button>
          <button
            type="button"
            onClick={() => { setMode("login"); setError(""); }}
            className={`flex-1 rounded-full py-1.5 text-sm font-semibold ${mode === "login" ? "bg-white shadow-xs" : "text-slate-600"}`}
          >
            Se connecter
          </button>
        </div>
        {error && <p role="alert" className="rounded-xl bg-red-50 p-2.5 text-xs text-red-800">{error}</p>}
        <form onSubmit={handleSubmit} className="space-y-3">
          {mode === "register" && (
            <label className="grid gap-1 text-sm font-semibold">
              Nom complet
              <input
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                className="rounded-xl border border-slate-300 px-3 py-2 font-normal"
              />
            </label>
          )}
          <label className="grid gap-1 text-sm font-semibold">
            Identifiant
            <input
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="rounded-xl border border-slate-300 px-3 py-2 font-normal"
            />
          </label>
          <label className="grid gap-1 text-sm font-semibold">
            Mot de passe
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="rounded-xl border border-slate-300 px-3 py-2 font-normal"
            />
          </label>
          <button type="submit" disabled={busy} className="btn primary w-full">
            {busy ? "Enregistrement…" : mode === "register" ? "Créer mon compte et enregistrer" : "Se connecter et enregistrer"}
          </button>
        </form>
      </div>
    </div>
  );
}
