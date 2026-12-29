import { useState } from "react";

import { api } from "../api";
import type { Report } from "../types";

interface Props {
  report: Report;
  applicationId: string;
  onApprove?: () => void;
  onSaveForm?: (values: Record<string, string | null>) => void;
}

export const statusLabels = {
  INCOMPLETE: "Incomplet", BLOCKED: "Bloqué", READY_FOR_REVIEW: "À valider", APPROVED: "Validé",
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

export default function Checklist({ report, applicationId, onApprove, onSaveForm }: Props) {
  const [exportError, setExportError] = useState("");

  async function download(format: "pdf" | "json") {
    setExportError("");
    try {
      const blob = await api.exportFile(applicationId, format);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `dossier-${applicationId.slice(0, 8)}.${format}`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    } catch (cause) {
      setExportError(cause instanceof Error ? cause.message : String(cause));
    }
  }

  return (
    <div className="space-y-3">
      <p className="font-semibold">Statut : {statusLabels[report.status]}</p>
      {report.blocked_reason && <p className="text-sm">Motif du blocage : {report.blocked_reason}
        {report.blocked_by && ` · ${report.blocked_by}`}</p>}
      {report.created_at && <p className="text-sm">Créé le {new Date(report.created_at).toLocaleString("fr-FR")}</p>}
      {report.updated_at && <p className="text-sm">Modifié le {new Date(report.updated_at).toLocaleString("fr-FR")}</p>}
      <ul>
        {report.checklist.map((item) => (
          <li key={item.document_type}>
            {item.provided ? "✅" : "❌"} {item.label}
          </li>
        ))}
      </ul>
      {onSaveForm ? (
        <FormEditor key={JSON.stringify(report.form)} values={report.form} onSave={onSaveForm} />
      ) : (
        <dl className="grid gap-1 text-sm">
          {Object.entries(report.form).map(([name, value]) => (
            <div key={name}><dt className="inline font-semibold">{FIELD_LABELS[name] ?? name} : </dt><dd className="inline">{value || "À compléter"}</dd></div>
          ))}
        </dl>
      )}
      <ul className="text-sm">
        {report.issues.map((issue, index) => (
          <li key={index} className={issue.severity === "error" ? "text-red-700" : "text-amber-700"}>
            {issue.message}
          </li>
        ))}
      </ul>
      {onApprove && report.status === "READY_FOR_REVIEW" && (
        <button
          type="button"
          onClick={onApprove}
          className="rounded bg-indigo-700 px-3 py-1 text-white"
        >
          Valider le dossier
        </button>
      )}
      <p className="flex gap-4 text-sm text-indigo-700 underline">
        <button type="button" onClick={() => download("pdf")}>Exporter en PDF</button>
        <button type="button" onClick={() => download("json")}>Exporter en JSON</button>
      </p>
      {exportError && <p role="alert" className="text-red-700">{exportError}</p>}
    </div>
  );
}

function FormEditor({ values, onSave }: {
  values: Record<string, string>;
  onSave: (values: Record<string, string | null>) => void;
}) {
  const [draft, setDraft] = useState(values);
  return (
    <form className="space-y-2" onSubmit={(event) => {
      event.preventDefault();
      const changes = Object.fromEntries(Object.entries(draft).filter(([key, value]) => value !== values[key]));
      onSave(changes);
    }}>
      <h3 className="font-semibold">Formulaire prérempli</h3>
      {Object.entries(draft).map(([name, value]) => (
        <label key={name} className="grid gap-1 text-sm">
          <span className="font-semibold text-slate-700">{FIELD_LABELS[name] ?? name}</span>
          <input className="rounded-xl border border-slate-300 px-3 py-1.5" value={value}
            placeholder="À compléter" onChange={(event) => setDraft({ ...draft, [name]: event.target.value })} />
        </label>
      ))}
      <button className="rounded border px-3 py-1" type="submit">Enregistrer les corrections</button>
    </form>
  );
}
