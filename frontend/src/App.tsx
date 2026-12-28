import { useEffect, useState } from "react";

import { api } from "./api";
import Avatar from "./components/Avatar";
import Chat, { type Message } from "./components/Chat";
import Checklist from "./components/Checklist";
import DocumentViewer, { type LoadedDocument } from "./components/DocumentViewer";
import { useSpeech, type AvatarState } from "./hooks/useSpeech";
import type { Procedure, Report } from "./types";

const STATUS = { idle: "Disponible", listening: "Je vous écoute", thinking: "Un instant…", speaking: "Je vous réponds" };

export default function App() {
  const [procedures, setProcedures] = useState<Procedure[]>([]);
  const [procedureId, setProcedureId] = useState("");
  const [applicationId, setApplicationId] = useState("");
  const [documents, setDocuments] = useState<LoadedDocument[]>([]);
  const [report, setReport] = useState<Report>();
  const [messages, setMessages] = useState<Message[]>([]);
  const [error, setError] = useState("");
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
          { result, url, file },
        ]);
        setReport(await api.report(applicationId));
      }
      const next = await api.report(applicationId);
      setReport(next);
      say(next.issues.length ? next.issues.map((i) => i.message).join(" ")
        : "Votre dossier est complet, prêt pour validation.");
    } catch (cause) {
      fail(cause);
    }
  }

  async function reclassify(doc: LoadedDocument, chosenType: string) {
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

  return (
    <main className="mx-auto max-w-6xl p-4">
      <header className="mb-5 flex flex-wrap items-center gap-3">
        <h1 className="mr-auto text-3xl font-extrabold">N7-Assistant</h1>
        <select value={procedureId} onChange={(e) => start(e.target.value)} className="btn">
          <option value="" disabled>Choisir une démarche</option>
          {procedures.map((p) => <option key={p.id} value={p.id}>{p.title}</option>)}
        </select>
        <button onClick={speech.toggleMute} className="btn">{speech.muted ? "Activer le son" : "Couper le son"}</button>
      </header>
      {error && <p role="alert" className="mb-4 rounded-xl bg-red-100 p-3 text-red-900">{error}</p>}
      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
        <section className="space-y-3 lg:sticky lg:top-4">
          <div className="stage mx-auto max-w-md"><Avatar state={avatar} mouth={speech.mouth} cue={speech.cue} /></div>
          <p aria-live="polite" className="text-center font-semibold">{STATUS[avatar]}</p>
          {applicationId
            ? <Chat messages={messages} onAsk={ask} listening={avatar === "listening"} onListen={() => speech.listen(ask)} />
            : <p className="text-center">Choisissez une démarche pour commencer l’échange.</p>}
        </section>
        <div className="space-y-5">
          <section className="panel space-y-3">
            <h2 className="text-xl font-extrabold">Vos documents</h2>
            {applicationId && <input key={applicationId} type="file" multiple accept=".txt,.pdf,.png,.jpg,.jpeg"
              className="w-full rounded-xl border-2 border-dashed border-teal-700 p-4"
              onChange={(e) => e.target.files && upload(e.target.files)} />}
            <DocumentViewer documents={documents} issues={report?.issues ?? []} onChangeType={reclassify} onSaveFields={saveFields} />
          </section>
          <section className="panel space-y-3">
            <h2 className="text-xl font-extrabold">Votre dossier</h2>
            {report && <Checklist report={report} applicationId={applicationId}
              onApprove={(reviewer) => api.approve(applicationId, reviewer).then(setReport).catch(fail)} />}
          </section>
        </div>
      </div>
    </main>
  );
}
