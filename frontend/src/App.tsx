import { useEffect, useState } from "react";

import { api } from "./api";
import Avatar from "./components/Avatar";
import Chat, { type Message } from "./components/Chat";
import Checklist from "./components/Checklist";
import DocumentViewer, { type LoadedDocument } from "./components/DocumentViewer";
import { useSpeech, type AvatarState } from "./hooks/useSpeech";
import type { Procedure, Report } from "./types";

export default function App() {
  const [procedures, setProcedures] = useState<Procedure[]>([]);
  const [procedureId, setProcedureId] = useState("");
  const [applicationId, setApplicationId] = useState("");
  const [documents, setDocuments] = useState<LoadedDocument[]>([]);
  const [report, setReport] = useState<Report>();
  const [messages, setMessages] = useState<Message[]>([]);
  const [error, setError] = useState("");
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

  async function start(id: string) {
    try {
      setError("");
      const application = await api.createApplication(id);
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

  async function upload(files: FileList) {
    try {
      setError("");
      setAvatar("thinking");
      for (const file of Array.from(files)) {
        const result = await api.upload(applicationId, file);
        const type = file.type || "text/plain";
        const url = URL.createObjectURL(new Blob([file], { type: `${type};charset=utf-8` }));
        setDocuments((list) => [
          ...list.filter(
            (d) => result.document_type === "UNKNOWN" || d.result.document_type !== result.document_type,
          ),
          { result, url },
        ]);
      }
      const next = await api.report(applicationId);
      setReport(next);
      say(next.issues.length ? next.issues.map((i) => i.message).join(" ")
        : "Votre dossier est complet, prêt pour validation.");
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
        if (removed) URL.revokeObjectURL(removed.url);
        return list.filter((item) => item.result.document_id !== documentId);
      });
      setReport(await api.report(applicationId));
    } catch (cause) {
      fail(cause);
    }
  }

  return (
    <main className="mx-auto max-w-7xl p-4">
      <header className="mb-4 flex flex-wrap items-center gap-3">
        <h1 className="mr-auto text-2xl font-bold">N7-Assistant</h1>
        <select value={procedureId} onChange={(event) => start(event.target.value)}
          className="rounded border px-2 py-1">
          <option value="" disabled>Choisir une démarche</option>
          {procedures.map((p) => <option key={p.id} value={p.id}>{p.title}</option>)}
        </select>
        <button onClick={speech.toggleMute} className="rounded border px-2 py-1">
          {speech.muted ? "🔇 Son coupé" : "🔊 Son actif"}
        </button>
      </header>

      {error && <p role="alert" className="mb-3 rounded bg-red-100 p-2 text-red-800">{error}</p>}

      <div className="grid gap-4 lg:grid-cols-3">
        <section className="space-y-3 rounded-xl border p-4">
          <Avatar state={avatar} />
          {applicationId && (
            <Chat messages={messages} onAsk={ask}
              onListen={speech.canListen ? () => speech.listen(ask) : undefined} />
          )}
        </section>

        <section className="space-y-3 rounded-xl border p-4">
          <h2 className="font-bold">Documents</h2>
          {applicationId && (
            <input key={applicationId} type="file" multiple accept=".txt,.pdf,.png,.jpg,.jpeg"
              onChange={(event) => {
                if (event.target.files) upload(event.target.files);
              }} />
          )}
          <DocumentViewer documents={documents} issues={report?.issues ?? []} onRemove={removeDocument} />
        </section>

        <section className="space-y-3 rounded-xl border p-4">
          <h2 className="font-bold">Dossier</h2>
          {report && (
            <Checklist report={report} applicationId={applicationId}
              onSaveForm={saveForm}
              onApprove={(reviewer) => api.approve(applicationId, reviewer).then(setReport).catch(fail)} />
          )}
        </section>
      </div>
    </main>
  );
}
