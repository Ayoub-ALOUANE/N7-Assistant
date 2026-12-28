import { useEffect, useState } from "react";

import { api, setAuthToken, setUnauthorizedHandler } from "./api";
import { readSession, saveSession, type Session } from "./auth";
import Avatar from "./components/Avatar";
import Chat, { type Message } from "./components/Chat";
import Checklist from "./components/Checklist";
import DocumentViewer, { type LoadedDocument } from "./components/DocumentViewer";
import LoginPage from "./components/LoginPage";
import StudentTracking from "./components/StudentTracking";
import ValidatorWorkspace from "./components/ValidatorWorkspace";
import { readHistory, saveHistory } from "./studentHistory";
import { blockedDataMessage, modificationLockMessage } from "./reportStatus";
import { useSpeech, type AvatarState } from "./hooks/useSpeech";
import type { Procedure, Report, User } from "./types";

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

  async function login(username: string, password: string) {
    const result = await api.login(username, password);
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

  if (!session) return <LoginPage onLogin={login} notice={notice} />;
  return <Workspace key={session.user.username} user={session.user} onLogout={logout} />;
}

function Workspace({ user, onLogout }: { user: User; onLogout: () => void }) {
  const isStudent = user.role === "student";
  const [studentView, setStudentView] = useState<"prepare" | "tracking">(
    () => readHistory().length ? "tracking" : "prepare",
  );
  const [history, setHistory] = useState<string[]>(readHistory);
  const [procedures, setProcedures] = useState<Procedure[]>([]);
  const [procedureId, setProcedureId] = useState("");
  const [applicationId, setApplicationId] = useState("");
  const [documents, setDocuments] = useState<LoadedDocument[]>([]);
  const [report, setReport] = useState<Report>();
  const [messages, setMessages] = useState<Message[]>([]);
  const [error, setError] = useState("");
  const [deletingId, setDeletingId] = useState("");
  const [avatar, setAvatar] = useState<AvatarState>("idle");
  const speech = useSpeech(setAvatar);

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
  }, []);

  useEffect(() => { saveHistory(history); }, [history]);

  useEffect(() => {
    let active = true;
    if (isStudent && applicationId) {
      api.report(applicationId).then((result) => { if (active) setReport(result); })
        .catch((cause) => { if (active) fail(cause); });
    }
    return () => { active = false; };
  }, [isStudent, applicationId]);

  async function start(id: string) {
    try {
      setError("");
      const application = await api.createApplication(id);
      setHistory((ids) => ids.includes(application.id) ? ids : [...ids, application.id]);
      setProcedureId(id);
      setApplicationId(application.id);
      setDocuments([]);
      setMessages([]);
      setReport(await api.report(application.id));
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
      setHistory((ids) => ids.filter((item) => item !== id));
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
          { result, url },
        ]);
      } catch (cause) {
        failures.push(`${file.name} : ${cause instanceof Error ? cause.message : String(cause)}`);
      }
    }
    try {
      // Always refresh the report so the checklist reflects documents uploaded
      // before a possible rejection.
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

  async function ask(question: string) {
    try {
      setError("");
      setAvatar("thinking");
      setMessages((list) => [...list, { from: "user", text: question }]);
      const reply = await api.chat(procedureId, applicationId, question);
      say(reply.answer, reply.citations.map((c) => `${c.source} § ${c.section}`).join(", "));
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
    <main className="mx-auto max-w-7xl p-4">
      <header className="mb-4 flex flex-wrap items-center gap-3">
        <h1 className="mr-auto text-2xl font-bold">N7-Assistant</h1>
        {isStudent && <>
          <button className={`rounded border px-3 py-1 ${studentView === "tracking" ? "bg-indigo-100" : ""}`}
            aria-pressed={studentView === "tracking"} onClick={() => setStudentView("tracking")}>Mes dossiers</button>
          <button className="rounded border px-3 py-1" onClick={newApplication}>Nouveau dossier</button>
          {studentView === "prepare" && <>
            <select value={procedureId} onChange={(event) => start(event.target.value)}
              className="rounded border px-2 py-1">
              <option value="" disabled>Choisir une démarche</option>
              {procedures.map((p) => <option key={p.id} value={p.id}>{p.title}</option>)}
            </select>
            <button onClick={speech.toggleMute} className="rounded border px-2 py-1">
              {speech.muted ? "🔇 Son coupé" : "🔊 Son actif"}
            </button>
          </>}
        </>}
        <span className="rounded bg-indigo-100 px-3 py-1 text-sm">
          {isStudent ? "Espace étudiant" : "Espace validateur"} · {user.display_name}
        </span>
        <button className="rounded border px-3 py-1" onClick={onLogout}>Se déconnecter</button>
      </header>

      {error && <p role="alert" className="mb-3 rounded bg-red-100 p-2 text-red-800">{error}</p>}

      {!isStudent && <ValidatorWorkspace procedures={procedures} />}
      {isStudent && studentView === "tracking" && (
        <StudentTracking
          ids={history}
          procedures={procedures}
          onEdit={editApplication}
          onDelete={removeApplication}
        />
      )}
      {isStudent && studentView === "prepare" && <div className="grid gap-4 lg:grid-cols-3">
        <section className="space-y-3 rounded-xl border p-4">
          <Avatar state={avatar} />
          {applicationId && (
            <Chat messages={messages} onAsk={ask}
              onListen={speech.canListen ? () => speech.listen(ask) : undefined} />
          )}
        </section>

        <section className="space-y-3 rounded-xl border p-4">
          <h2 className="font-bold">Documents</h2>
          {applicationId && canModify && (
            <>
              <input key={applicationId} type="file" multiple accept=".txt,.pdf,.png,.jpg,.jpeg"
                onChange={(event) => {
                  if (event.target.files) upload(event.target.files);
                }} />
              <p className="text-sm text-slate-600">
                Pour remplacer un document, importez un nouveau fichier du même type.
              </p>
            </>
          )}
          {statusNotice && (
            <p className="rounded border border-amber-300 bg-amber-50 p-2 text-sm text-amber-900">
              {statusNotice}
            </p>
          )}
          <DocumentViewer
            documents={documents}
            issues={report?.issues ?? []}
            onRemove={canModify ? removeDocument : undefined}
          />
        </section>

        <section className="space-y-3 rounded-xl border p-4">
          <h2 className="font-bold">Dossier</h2>
          {report && (
            <>
              <Checklist
                report={report}
                applicationId={applicationId}
                onSaveForm={canModify ? saveForm : undefined}
              />
              <div className="flex flex-wrap gap-2">
                <button className="rounded bg-indigo-700 px-3 py-1 text-white"
                  onClick={() => setStudentView("tracking")}>Consulter le suivi de mes dossiers</button>
                <button
                  type="button"
                  disabled={deletingId === applicationId}
                  onClick={() => removeApplication(applicationId)}
                  className="rounded border border-red-700 px-3 py-1 text-red-700 disabled:opacity-50"
                >
                  {deletingId === applicationId ? "Suppression…" : "Supprimer le dossier"}
                </button>
              </div>
            </>
          )}
        </section>
      </div>}
    </main>
  );
}
