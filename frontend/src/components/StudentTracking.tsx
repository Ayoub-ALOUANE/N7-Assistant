import { useEffect, useState } from "react";

import { api } from "../api";
import { blockedDataMessage, modificationLockMessage } from "../reportStatus";
import type { Procedure, Report } from "../types";
import Checklist, { statusLabels } from "./Checklist";

interface Props {
  ids: string[];
  procedures: Procedure[];
  onEdit: (id: string) => Promise<void>;
  onDelete: (id: string) => Promise<boolean>;
}

export default function StudentTracking({ ids, procedures, onEdit, onDelete }: Props) {
  const [reports, setReports] = useState<Report[]>([]);
  const [selected, setSelected] = useState("");
  const [error, setError] = useState("");
  const [openingId, setOpeningId] = useState("");
  const [deletingId, setDeletingId] = useState("");
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    let active = true;
    Promise.allSettled(ids.map((id) => api.report(id))).then((results) => {
      if (!active) return;
      setReports(results.flatMap((result) => result.status === "fulfilled" ? [result.value] : []));
      setError(results.some((result) => result.status === "rejected")
        ? "Certains dossiers ne sont plus disponibles." : "");
    });
    return () => { active = false; };
  }, [ids, refresh]);

  async function edit(id: string) {
    setOpeningId(id);
    try {
      await onEdit(id);
    } finally {
      setOpeningId("");
    }
  }

  async function remove(id: string) {
    setDeletingId(id);
    try {
      if (await onDelete(id)) {
        setReports((items) => items.filter((item) => item.application_id !== id));
        if (selected === id) setSelected("");
      }
    } finally {
      setDeletingId("");
    }
  }

  const current = reports.find((item) => item.application_id === selected);
  const lockMessage = current ? modificationLockMessage(current) : null;
  const blockedNotice = current ? blockedDataMessage(current) : null;
  const statusNotice = lockMessage ?? blockedNotice;
  const editable = current !== undefined && lockMessage === null;
  const busy = current ? openingId === current.application_id || deletingId === current.application_id : false;
  return (
    <section className="space-y-4">
      <div className="flex items-center justify-between">
        <h2 className="text-xl font-semibold">Mes dossiers</h2>
        <button className="rounded border px-3 py-1" onClick={() => setRefresh((value) => value + 1)}>Actualiser</button>
      </div>
      <p className="text-sm">Historique des dossiers créés dans ce navigateur. Vous pouvez modifier ou supprimer vos dossiers.</p>
      {error && <p role="alert" className="text-red-700">{error}</p>}
      {ids.length === 0 && <p>Aucun dossier enregistré dans ce navigateur.</p>}
      <div className="grid gap-4 md:grid-cols-3">
        <aside className="space-y-2">
          {reports.map((item) => (
            <button key={item.application_id} aria-pressed={selected === item.application_id}
              onClick={() => setSelected(item.application_id)}
              className={`block w-full rounded border p-3 text-left ${selected === item.application_id ? "bg-indigo-100" : ""}`}>
              <span className="block font-semibold">{procedures.find((p) => p.id === item.procedure_id)?.title ?? item.procedure_id}</span>
              <span className="block">{statusLabels[item.status]} · {item.application_id.slice(0, 8)}</span>
              <span className="text-sm">{item.created_at ? new Date(item.created_at).toLocaleString("fr-FR") : "Date inconnue"}</span>
            </button>
          ))}
        </aside>
        {current && <section className="space-y-3 rounded-xl border p-4 md:col-span-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-semibold">Suivi du dossier</h3>
            <div className="flex flex-wrap gap-2">
              {editable && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => edit(current.application_id)}
                  className="rounded bg-indigo-700 px-3 py-1 text-white disabled:opacity-50"
                >
                  {openingId === current.application_id ? "Ouverture…" : "Modifier le dossier"}
                </button>
              )}
              <button
                type="button"
                disabled={busy}
                onClick={() => remove(current.application_id)}
                className="rounded border border-red-700 px-3 py-1 text-red-700 disabled:opacity-50"
              >
                {deletingId === current.application_id ? "Suppression…" : "Supprimer le dossier"}
              </button>
            </div>
          </div>
          {statusNotice && (
            <p className="rounded border border-amber-300 bg-amber-50 p-2 text-sm text-amber-900">
              {statusNotice}
            </p>
          )}
          <Checklist report={current} applicationId={current.application_id} />
          {current.approved_by && <p className="mt-2 text-sm">Validé par {current.approved_by}</p>}
        </section>}
      </div>
    </section>
  );
}
