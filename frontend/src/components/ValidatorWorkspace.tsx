import { useEffect, useState } from "react";

import { api } from "../api";
import type { Application, Procedure, Report } from "../types";
import Checklist, { statusLabels } from "./Checklist";

const DOC_LABELS: Record<string, string> = {
  CIN: "Carte d'identité (CIN)",
  CERTIFICAT_SCOLARITE: "Certificat de scolarité",
  ATTESTATION_REVENUS: "Attestation de revenus",
  RELEVE_NOTES: "Relevé de notes",
  DIPLOME: "Diplôme",
  CONVENTION_STAGE: "Convention de stage",
  UNKNOWN: "Document non reconnu",
};

const FIELD_LABELS: Record<string, string> = {
  nom: "Nom",
  prenom: "Prénom",
  date_naissance: "Date de naissance",
  numero_cin: "Numéro CIN",
  etablissement: "Établissement",
  annee_universitaire: "Année universitaire",
  mention: "Mention",
  revenu_annuel: "Revenu annuel",
  date_emission: "Date d’émission",
  moyenne: "Moyenne",
  intitule_diplome: "Intitulé du diplôme",
  entreprise: "Entreprise",
};

const BADGE_STYLE: Record<Report["status"], string> = {
  INCOMPLETE: "bg-amber-100 text-amber-900",
  BLOCKED: "bg-red-100 text-red-900",
  READY_FOR_REVIEW: "bg-teal-100 text-teal-900",
  APPROVED: "bg-emerald-100 text-emerald-900",
};

export default function ValidatorWorkspace({ procedures }: { procedures: Procedure[] }) {
  const [applications, setApplications] = useState<Application[]>([]);
  const [filter, setFilter] = useState<"ALL" | Report["status"]>("ALL");
  const [selectedId, setSelectedId] = useState("");
  const [application, setApplication] = useState<Application>();
  const [report, setReport] = useState<Report>();
  const [loadingList, setLoadingList] = useState(true);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [busy, setBusy] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [rejectReason, setRejectReason] = useState("");

  useEffect(() => {
    let active = true;
    setLoadingList(true);
    api.applications()
      .then((items) => {
        if (active) setApplications(items);
      })
      .catch((cause: Error) => {
        if (active) setError(cause.message);
      })
      .finally(() => {
        if (active) setLoadingList(false);
      });
    return () => { active = false; };
  }, [refresh]);

  useEffect(() => {
    let active = true;
    setApplication(undefined);
    setReport(undefined);
    setRejectReason("");
    if (selectedId) {
      setLoadingDetail(true);
      Promise.all([api.application(selectedId), api.report(selectedId)])
        .then(([item, result]) => {
          if (active) {
            setApplication(item);
            setReport(result);
          }
        })
        .catch((cause: Error) => {
          if (active) setError(cause.message);
        })
        .finally(() => {
          if (active) setLoadingDetail(false);
        });
    }
    return () => { active = false; };
  }, [selectedId, refresh]);

  async function decide(operation: () => Promise<Report>) {
    setBusy(true);
    setError("");
    try {
      const result = await operation();
      setReport(result);
      setApplications((items) =>
        items.map((item) => (item.id === selectedId ? { ...item, status: result.status } : item)),
      );
      setRejectReason("");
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
  const visible = filter === "ALL" ? applications : applications.filter((a) => a.status === filter);
  const groupedByUser = visible.reduce<Record<string, Application[]>>((acc, item) => {
    const owner = item.owner || "Dossiers hérités";
    (acc[owner] ??= []).push(item);
    return acc;
  }, {});
  const userEntries = Object.entries(groupedByUser).sort(([a], [b]) => a.localeCompare(b));

  return (
    <section className="space-y-5">
      <div className="panel flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-extrabold">Espace validateur</h1>
          <p className="text-sm text-slate-600">
            Examinez les pièces reçues, validez les dossiers complets ou refusez avec un motif clair.
          </p>
        </div>
        <button
          type="button"
          className="btn text-sm"
          disabled={busy || deleting || loadingList}
          onClick={() => {
            setError("");
            setRefresh((v) => v + 1);
          }}
        >
          {loadingList ? "Actualisation…" : "Actualiser"}
        </button>
      </div>

      {error && <p role="alert" className="rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-800">{error}</p>}

      <div className="grid items-start gap-5 md:grid-cols-[300px_minmax(0,1fr)]">
        <aside className="panel space-y-3 md:sticky md:top-20">
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-bold">File d’attente ({visible.length})</h2>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {(["ALL", "READY_FOR_REVIEW", "INCOMPLETE", "BLOCKED", "APPROVED"] as const).map((status) => (
              <button
                key={status}
                type="button"
                onClick={() => setFilter(status)}
                className={`rounded-full px-2.5 py-1 text-xs font-semibold ${
                  filter === status
                    ? "bg-[#17233f] text-white"
                    : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                }`}
              >
                {status === "ALL" ? "Tous" : statusLabels[status]}
              </button>
            ))}
          </div>

          {loadingList && <p className="text-sm text-slate-500">Chargement des dossiers…</p>}
          {!loadingList && visible.length === 0 && (
            <p className="rounded-xl bg-slate-50 p-3 text-sm text-slate-500">Aucun dossier dans cette file.</p>
          )}
          <div className="max-h-[60vh] space-y-4 overflow-y-auto pr-1">
            {userEntries.map(([owner, items]) => (
              <div key={owner} className="space-y-1.5">
                <div className="flex items-center justify-between px-1 text-xs font-bold text-slate-600">
                  <span>Étudiant : {owner}</span>
                  <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px]">
                    {items.length}/{procedures.length || items.length}
                  </span>
                </div>
                {items.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    disabled={busy || deleting}
                    onClick={() => {
                      setError("");
                      setSelectedId(item.id);
                    }}
                    aria-pressed={selectedId === item.id}
                    className={`block w-full rounded-2xl border p-3 text-left transition ${
                      selectedId === item.id
                        ? "border-teal-700 bg-teal-50/70"
                        : "border-slate-200 bg-white hover:border-slate-300"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <span className="font-bold text-slate-900">{title(item.procedure_id)}</span>
                      <span className={`shrink-0 rounded-full px-2 py-0.5 text-xs font-semibold ${BADGE_STYLE[item.status]}`}>
                        {statusLabels[item.status]}
                      </span>
                    </div>
                    <span className="mt-1 block text-xs text-slate-500">
                      Dossier {item.id.slice(0, 8)} · {item.created_at ? new Date(item.created_at).toLocaleString("fr-FR") : "Date inconnue"}
                    </span>
                  </button>
                ))}
              </div>
            ))}
          </div>
        </aside>

        <div className="space-y-4">
          {!selectedId && (
            <div className="panel py-12 text-center text-sm text-slate-500">
              Sélectionnez un dossier dans la file de gauche pour afficher les pièces et les champs extraits.
            </div>
          )}
          {selectedId && loadingDetail && (
            <div className="panel py-8 text-center text-sm text-slate-500">Chargement du dossier…</div>
          )}

          {application && report && !loadingDetail && (
            <>
              <section className="panel space-y-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="text-xl font-extrabold">{title(application.procedure_id)}</h2>
                      <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${BADGE_STYLE[report.status]}`}>
                        {statusLabels[report.status]}
                      </span>
                    </div>
                    <p className="mt-1 text-xs text-slate-500">
                      Réf. {application.id.slice(0, 8)}
                      {application.owner ? ` · Étudiant : ${application.owner}` : ""}
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {report.status === "READY_FOR_REVIEW" && (
                      <button
                        type="button"
                        disabled={busy || deleting}
                        onClick={() => decide(() => api.approve(selectedId))}
                        className="btn primary text-sm"
                      >
                        {busy ? "Validation…" : "Valider le dossier"}
                      </button>
                    )}
                    {report.blocked_reason && (
                      <button
                        type="button"
                        disabled={busy || deleting}
                        onClick={() => decide(() => api.reopen(selectedId))}
                        className="btn text-sm"
                      >
                        Lever le refus
                      </button>
                    )}
                    <button
                      type="button"
                      disabled={busy || deleting}
                      onClick={remove}
                      className="btn border-red-300 text-sm text-red-700"
                    >
                      {deleting ? "Suppression…" : "Supprimer"}
                    </button>
                  </div>
                </div>

                {report.approved_by && (
                  <p className="rounded-xl bg-emerald-50 p-3 text-sm font-semibold text-emerald-900">
                    Dossier validé par {report.approved_by}.
                  </p>
                )}
                {report.blocked_reason && (
                  <p className="rounded-xl bg-red-50 p-3 text-sm text-red-900">
                    <strong>Refusé / bloqué :</strong> {report.blocked_reason}
                    {report.blocked_by ? ` (${report.blocked_by})` : ""}
                  </p>
                )}

                {!report.blocked_reason && (
                  <form
                    className="flex flex-col gap-2 rounded-2xl border border-slate-200 bg-slate-50 p-3 sm:flex-row sm:items-end"
                    onSubmit={(event) => {
                      event.preventDefault();
                      if (rejectReason.trim().length >= 3) {
                        decide(() => api.block(selectedId, rejectReason.trim()));
                      }
                    }}
                  >
                    <label className="grid flex-1 gap-1 text-xs font-semibold text-slate-700">
                      Refuser / bloquer avec un motif
                      <input
                        value={rejectReason}
                        onChange={(e) => setRejectReason(e.target.value)}
                        required
                        minLength={3}
                        maxLength={500}
                        placeholder="Ex. : Attestation de revenus expirée ou photo illisible"
                        className="rounded-xl border border-slate-300 bg-white px-3 py-1.5 text-sm font-normal"
                      />
                    </label>
                    <button
                      type="submit"
                      disabled={busy || deleting || rejectReason.trim().length < 3}
                      className="btn border-red-300 text-sm text-red-700"
                    >
                      Refuser avec motif
                    </button>
                  </form>
                )}
              </section>

              <section className="panel space-y-3">
                <h3 className="text-lg font-bold">Pièces et champs extraits</h3>
                {application.documents.length === 0 ? (
                  <p className="text-sm text-slate-500">Aucun document importé dans ce dossier.</p>
                ) : (
                  <div className="space-y-3">
                    {application.documents.map((doc) => (
                      <ValidatorDocumentCard
                        key={doc.document_id}
                        applicationId={selectedId}
                        doc={doc}
                      />
                    ))}
                  </div>
                )}
              </section>

              <section className="panel space-y-3">
                <h3 className="text-lg font-bold">Checklist et export</h3>
                <Checklist report={report} applicationId={selectedId} />
              </section>
            </>
          )}
        </div>
      </div>
    </section>
  );
}

function ValidatorDocumentCard({
  applicationId,
  doc,
}: {
  applicationId: string;
  doc: Application["documents"][number];
}) {
  const [preview, setPreview] = useState<{ url: string; mime: string } | null>(null);
  const [loading, setLoading] = useState(false);
  const [unavailable, setUnavailable] = useState("");
  const [open, setOpen] = useState(false);

  useEffect(() => {
    return () => {
      if (preview?.url) URL.revokeObjectURL(preview.url);
    };
  }, [preview]);

  async function togglePreview() {
    if (open) {
      setOpen(false);
      return;
    }
    if (preview) {
      setOpen(true);
      return;
    }
    setLoading(true);
    setUnavailable("");
    try {
      const loaded = await api.documentFile(applicationId, doc.document_id);
      setPreview(loaded);
      setOpen(true);
    } catch (cause) {
      setUnavailable(cause instanceof Error ? cause.message : "Aperçu indisponible");
    } finally {
      setLoading(false);
    }
  }

  const isImage =
    /\.(png|jpe?g)$/i.test(doc.filename) || preview?.mime.startsWith("image/");

  return (
    <article className="grid gap-4 rounded-2xl border border-slate-200 bg-slate-50/50 p-4 md:grid-cols-2">
      <div className="space-y-2 border-b border-slate-200 pb-3 md:border-b-0 md:border-r md:pb-0 md:pr-4">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <h4 className="font-bold text-slate-900">
              {DOC_LABELS[doc.document_type] ?? doc.document_type}
            </h4>
            <p className="text-xs text-slate-600">
              Fichier : {doc.filename} · Confiance : {Math.round(doc.confidence * 100)} %
            </p>
          </div>
          <button
            type="button"
            disabled={loading}
            onClick={togglePreview}
            className="btn px-3 py-1 text-xs"
          >
            {loading ? "Chargement…" : open ? "Masquer le document" : "Voir le document"}
          </button>
        </div>

        {unavailable && <p className="text-xs text-slate-500">{unavailable}</p>}

        {open && preview && (
          <div className="space-y-1.5">
            {isImage ? (
              <img
                src={preview.url}
                alt={doc.filename}
                className="max-h-80 w-full rounded-xl border border-slate-200 bg-white object-contain"
              />
            ) : (
              <iframe
                src={preview.url}
                title={doc.filename}
                className="h-72 w-full rounded-xl border border-slate-200 bg-white"
              />
            )}
            <a
              href={preview.url}
              target="_blank"
              rel="noreferrer"
              className="inline-block text-xs font-semibold text-teal-800 underline"
            >
              Ouvrir dans un nouvel onglet
            </a>
          </div>
        )}

        {doc.warnings.map((w) => (
          <p key={w} className="text-xs text-amber-800">• {w}</p>
        ))}
      </div>

      <dl className="grid content-start gap-1.5 text-sm">
        {Object.keys(doc.fields).length === 0 ? (
          <p className="text-slate-500">Aucun champ extrait.</p>
        ) : (
          Object.entries(doc.fields).map(([name, field]) => (
            <div key={name} className="flex items-baseline justify-between gap-2 border-b border-slate-100 pb-1">
              <dt className="text-slate-600">
                {FIELD_LABELS[name] ?? name}
                {(field.needs_verification || field.confidence < 0.6) && (
                  <span className="ml-1.5 rounded bg-amber-100 px-1.5 py-0.5 text-[11px] font-semibold text-amber-800">
                    à vérifier
                  </span>
                )}
              </dt>
              <dd className="font-semibold text-slate-900">{field.value}</dd>
            </div>
          ))
        )}
      </dl>
    </article>
  );
}
