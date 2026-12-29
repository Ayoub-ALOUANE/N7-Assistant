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
          { result, url, file },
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
            </nav>
          )}
          <span className="rounded-full bg-slate-100 px-3 py-1 text-xs font-semibold text-slate-700">
            {isStudent ? "Étudiant" : "Validateur"} · {user.display_name}
          </span>
          <button type="button" className="btn text-sm" onClick={onLogout}>
            Se déconnecter
          </button>
        </div>
      </header>

      <main className="mx-auto max-w-6xl p-4 sm:p-6">
        {error && <p role="alert" className="mb-4 rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-900">{error}</p>}

        {!isStudent && <ValidatorWorkspace procedures={procedures} />}
        {isStudent && studentView === "tracking" && (
          <StudentTracking
            ids={history}
            procedures={procedures}
            onEdit={editApplication}
            onDelete={removeApplication}
          />
        )}
        {isStudent && studentView === "prepare" && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-3">
              <select value={procedureId} onChange={(e) => start(e.target.value)} className="btn text-sm">
                <option value="" disabled>Choisir une démarche</option>
                {procedures.map((p) => <option key={p.id} value={p.id}>{p.title}</option>)}
              </select>
              <button type="button" onClick={speech.toggleMute} className="btn text-sm">
                {speech.muted ? "Activer le son" : "Couper le son"}
              </button>
            </div>
            <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
              <section className="space-y-3 lg:sticky lg:top-20">
                <div className="stage mx-auto max-w-md"><Avatar state={avatar} mouth={speech.mouth} cue={speech.cue} /></div>
                <p aria-live="polite" className="text-center font-semibold">{STATUS[avatar]}</p>
                {applicationId
                  ? <Chat messages={messages} onAsk={ask} listening={avatar === "listening"} onListen={() => speech.listen(ask)} />
                  : <p className="text-center text-slate-600">Choisissez une démarche pour commencer l’échange.</p>}
              </section>
              <div className="space-y-5">
                <section className="panel space-y-3">
                  <h2 className="text-xl font-extrabold">Vos documents</h2>
                  {applicationId && canModify && (
                    <input
                      key={applicationId}
                      type="file"
                      multiple
                      accept=".txt,.pdf,.png,.jpg,.jpeg"
                      className="w-full rounded-xl border-2 border-dashed border-teal-700 p-4"
                      onChange={(e) => e.target.files && upload(e.target.files)}
                    />
                  )}
                  {statusNotice && (
                    <p className="rounded-xl border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
                      {statusNotice}
                    </p>
                  )}
                  <DocumentViewer
                    documents={documents}
                    issues={report?.issues ?? []}
                    onChangeType={canModify ? reclassify : undefined}
                    onSaveFields={canModify ? saveFields : undefined}
                    onRemove={canModify ? removeDocument : undefined}
                  />
                </section>
                <section className="panel space-y-3">
                  <h2 className="text-xl font-extrabold">Votre dossier</h2>
                  {report && (
                    <>
                      <Checklist
                        report={report}
                        applicationId={applicationId}
                        onSaveForm={canModify ? saveForm : undefined}
                      />
                      <div className="flex flex-wrap gap-2 pt-2">
                        <button
                          type="button"
                          className="btn primary"
                          onClick={() => setStudentView("tracking")}
                        >
                          Consulter le suivi de mes dossiers
                        </button>
                        <button
                          type="button"
                          disabled={deletingId === applicationId}
                          onClick={() => removeApplication(applicationId)}
                          className="btn border-red-300 text-red-700"
                        >
                          {deletingId === applicationId ? "Suppression…" : "Supprimer le dossier"}
                        </button>
                      </div>
                    </>
                  )}
                </section>
              </div>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
