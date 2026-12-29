import { useEffect, useState } from "react";

import { api } from "../api";
import type { Application, Procedure, Report } from "../types";
import Checklist, { statusLabels } from "./Checklist";

export default function ValidatorWorkspace({ procedures }: { procedures: Procedure[] }) {
  const [applications, setApplications] = useState<Application[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [application, setApplication] = useState<Application>();
  const [report, setReport] = useState<Report>();
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [busy, setBusy] = useState(false);
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    let active = true;
    api.applications().then((items) => { if (active) setApplications(items); })
      .catch((cause: Error) => { if (active) setError(cause.message); });
    return () => { active = false; };
  }, [refresh]);

  useEffect(() => {
    let active = true;
    setApplication(undefined);
    setReport(undefined);
    if (selectedId) {
      Promise.all([api.application(selectedId), api.report(selectedId)])
        .then(([item, result]) => { if (active) { setApplication(item); setReport(result); } })
        .catch((cause: Error) => { if (active) setError(cause.message); });
    }
    return () => { active = false; };
  }, [selectedId, refresh]);

  async function decide(operation: () => Promise<Report>) {
    setBusy(true);
    setError("");
    try {
      const result = await operation();
      setReport(result);
      setApplications((items) => items.map((item) => item.id === selectedId
        ? { ...item, status: result.status } : item));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!selectedId) return;
    if (!window.confirm("Supprimer définitivement ce dossier ? Cette action est irréversible.")) return;
    setDeleting(true);
    setError("");
    try {
      await api.deleteApplication(selectedId);
      setApplications((items) => items.filter((item) => item.id !== selectedId));
      setSelectedId("");
      setApplication(undefined);
      setReport(undefined);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setDeleting(false);
    }
  }

  const title = (id: string) => procedures.find((item) => item.id === id)?.title ?? id;
  return (
    <section className="space-y-4">
      <div className="flex items-center justify-between">
        <h2 className="text-xl font-semibold">Espace validateur</h2>
        <button className="rounded border px-3 py-1" disabled={busy || deleting} onClick={() => {
          setError(""); setRefresh((value) => value + 1);
        }}>Actualiser</button>
      </div>
      {error && <p role="alert" className="text-red-700">{error}</p>}
      <div className="grid gap-4 md:grid-cols-3">
        <aside className="space-y-2 rounded-xl border p-4">
          <h3 className="font-semibold">Dossiers</h3>
          {applications.length === 0 && <p>Aucun dossier disponible.</p>}
          {applications.map((item) => (
            <button key={item.id} disabled={busy || deleting} onClick={() => { setError(""); setSelectedId(item.id); }}
              aria-pressed={selectedId === item.id}
              className={`block w-full rounded border p-2 text-left ${selectedId === item.id ? "bg-indigo-100" : ""}`}>
              <span className="block font-semibold">{title(item.procedure_id)}</span>
              <span className="block text-sm">{statusLabels[item.status]} · {item.id.slice(0, 8)}</span>
              <span className="block text-sm">{item.created_at ? new Date(item.created_at).toLocaleString("fr-FR") : "Date inconnue"}</span>
            </button>
          ))}
        </aside>
        <div className="space-y-4 md:col-span-2">
          {!selectedId && <p className="rounded border p-4">Sélectionnez un dossier à examiner.</p>}
          {application && report && <>
            <section className="space-y-3 rounded-xl border p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="font-semibold">Examen du dossier</h3>
                <button
                  type="button"
                  disabled={busy || deleting}
                  onClick={remove}
                  className="rounded border border-red-700 px-3 py-1 text-red-700 disabled:opacity-50"
                >
                  {deleting ? "Suppression…" : "Supprimer le dossier"}
                </button>
              </div>
              {application.documents.length === 0 && <p>Aucun document importé.</p>}
              {application.documents.map((document) => (
                <article key={document.document_id} className="rounded border p-3">
                  <h4 className="font-semibold">{document.document_type} · {document.filename}</h4>
                  <dl className="grid gap-1 text-sm">
                    {Object.entries(document.fields).map(([name, field]) => (
                      <div key={name}><dt className="inline font-semibold">{name} </dt><dd className="inline">{field.value}</dd></div>
                    ))}
                  </dl>
                </article>
              ))}
            </section>
            <section className="rounded-xl border p-4">
              <h3 className="mb-2 font-semibold">Rapport et validation</h3>
              {busy ? <p>Validation en cours…</p> : (
                <>
                  <Checklist report={report} applicationId={selectedId}
                    onApprove={() => decide(() => api.approve(selectedId))} />
                  {report.blocked_reason ? (
                    <button className="mt-3 rounded border px-3 py-1"
                      onClick={() => decide(() => api.reopen(selectedId))}>Lever le blocage manuel</button>
                  ) : (
                    <form className="mt-3 space-y-2" onSubmit={(event) => {
                      event.preventDefault();
                      const data = new FormData(event.currentTarget);
                      decide(() => api.block(selectedId, String(data.get("reason"))));
                    }}>
                      <h4 className="font-semibold">Bloquer le dossier</h4>
                      <textarea name="reason" required minLength={3} maxLength={500} placeholder="Motif du blocage"
                        className="block w-full rounded border px-2 py-1" />
                      <button className="rounded bg-red-700 px-3 py-1 text-white">Bloquer</button>
                    </form>
                  )}
                </>
              )}
              {report.approved_by && <p className="text-sm">Validé par {report.approved_by}</p>}
            </section>
          </>}
        </div>
      </div>
    </section>
  );
}
