import { useEffect, useState } from "react";

import { api } from "../api";
import { blockedDataMessage, modificationLockMessage } from "../reportStatus";
import type { Procedure, Report } from "../types";
import Checklist, { statusLabels } from "./Checklist";

interface Props {
  ids: string[];
  procedures: Procedure[];
  onStartNew: () => void;
  onEdit: (id: string) => Promise<void>;
  onDelete: (id: string) => Promise<boolean>;
}

const BADGE_STYLE: Record<Report["status"], string> = {
  INCOMPLETE: "bg-amber-100 text-amber-900",
  BLOCKED: "bg-red-100 text-red-900",
  READY_FOR_REVIEW: "bg-teal-100 text-teal-900",
  APPROVED: "bg-emerald-100 text-emerald-900",
};

export default function StudentTracking({ ids, procedures, onStartNew, onEdit, onDelete }: Props) {
  const [reports, setReports] = useState<Report[]>([]);
  const [selected, setSelected] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [openingId, setOpeningId] = useState("");
  const [deletingId, setDeletingId] = useState("");
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    let active = true;
    if (ids.length === 0) {
      setReports([]);
      return;
    }
    setLoading(true);
    Promise.allSettled(ids.map((id) => api.report(id))).then((results) => {
      if (!active) return;
      setReports(results.flatMap((result) => result.status === "fulfilled" ? [result.value] : []));
      setError(results.some((result) => result.status === "rejected")
        ? "Certains dossiers ne sont plus disponibles." : "");
      setLoading(false);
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
    <section className="space-y-5">
      <div className="panel flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-extrabold">Mes dossiers</h1>
          <p className="text-sm text-slate-600">
            Suivez l’avancement de vos démarches ou démarrez une nouvelle vérification.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className="btn text-sm" onClick={() => setRefresh((v) => v + 1)}>
            Actualiser
          </button>
          <button type="button" className="btn primary" onClick={onStartNew}>
            Commencer un dossier
          </button>
        </div>
      </div>

      {error && <p role="alert" className="rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-800">{error}</p>}
      {loading && <p className="panel text-sm text-slate-600">Chargement de vos dossiers…</p>}

      {!loading && ids.length === 0 && (
        <div className="panel space-y-3 text-center py-10">
          <p className="text-lg font-bold">Vous n’avez pas encore de dossier</p>
          <p className="mx-auto max-w-md text-sm text-slate-600">
            Préparez vos pièces et vérifiez qu’elles sont complètes et cohérentes avant de vous présenter au guichet.
          </p>
          <div className="pt-2">
            <button type="button" className="btn primary" onClick={onStartNew}>
              Commencer un dossier
            </button>
          </div>
        </div>
      )}

      {reports.length > 0 && (
        <div className="grid gap-4 md:grid-cols-3">
          <aside className="space-y-2">
            {reports.map((item) => (
              <button
                key={item.application_id}
                aria-pressed={selected === item.application_id}
                onClick={() => setSelected(item.application_id)}
                className={`block w-full rounded-2xl border p-3.5 text-left transition ${
                  selected === item.application_id
                    ? "border-teal-700 bg-teal-50/70"
                    : "border-slate-200 bg-white hover:border-slate-300"
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <span className="font-bold text-slate-900">
                    {procedures.find((p) => p.id === item.procedure_id)?.title ?? item.procedure_id}
                  </span>
                  <span className={`shrink-0 rounded-full px-2 py-0.5 text-xs font-semibold ${BADGE_STYLE[item.status]}`}>
                    {statusLabels[item.status]}
                  </span>
                </div>
                <span className="mt-1 block text-xs text-slate-500">
                  {item.created_at ? new Date(item.created_at).toLocaleString("fr-FR") : "Date inconnue"}
                </span>
              </button>
            ))}
          </aside>
          {current ? (
            <section className="panel space-y-3 md:col-span-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-xl font-bold">Suivi du dossier</h2>
                <div className="flex flex-wrap gap-2">
                  {editable && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => edit(current.application_id)}
                      className="btn primary text-sm"
                    >
                      {openingId === current.application_id ? "Ouverture…" : "Modifier le dossier"}
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => remove(current.application_id)}
                    className="btn border-red-300 text-sm text-red-700"
                  >
                    {deletingId === current.application_id ? "Suppression…" : "Supprimer mes données"}
                  </button>
                </div>
              </div>
              {statusNotice && (
                <p className="rounded-xl border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
                  {statusNotice}
                </p>
              )}
              <Checklist report={current} applicationId={current.application_id} />
              {current.approved_by && <p className="text-sm text-emerald-800 font-semibold">Validé par {current.approved_by}</p>}
            </section>
          ) : (
            <section className="panel flex items-center justify-center text-sm text-slate-500 md:col-span-2">
              Sélectionnez un dossier à gauche pour voir son détail.
            </section>
          )}
        </div>
      )}
    </section>
  );
}
