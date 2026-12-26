import { useState } from "react";
import type { Report } from "../types";

interface Props {
  report: Report;
  applicationId: string;
  onApprove: (reviewer: string) => void;
  onSaveForm: (values: Record<string, string | null>) => void;
}

export default function Checklist({ report, applicationId, onApprove, onSaveForm }: Props) {
  const exportUrl = (format: string) =>
    `/api/applications/${applicationId}/export?format=${format}`;

  return (
    <div className="space-y-3">
      <p className="font-semibold">Statut : {report.status}</p>
      <ul>
        {report.checklist.map((item) => (
          <li key={item.document_type}>
            {item.provided ? "✅" : "❌"} {item.label}
          </li>
        ))}
      </ul>
      <FormEditor key={JSON.stringify(report.form)} values={report.form} onSave={onSaveForm} />
      <ul className="text-sm">
        {report.issues.map((issue, index) => (
          <li key={index} className={issue.severity === "error" ? "text-red-700" : "text-amber-700"}>
            {issue.message}
          </li>
        ))}
      </ul>
      {report.status === "READY_FOR_REVIEW" && (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            onApprove(String(new FormData(event.currentTarget).get("reviewer")));
          }}
          className="flex gap-2"
        >
          <input name="reviewer" required minLength={2} placeholder="Nom du responsable"
            className="min-w-0 flex-1 rounded border px-2 py-1" />
          <button className="rounded bg-indigo-700 px-3 py-1 text-white">Valider</button>
        </form>
      )}
      <p className="flex gap-4 text-sm text-indigo-700 underline">
        <a href={exportUrl("pdf")}>Exporter en PDF</a>
        <a href={exportUrl("json")} target="_blank" rel="noreferrer">Exporter en JSON</a>
      </p>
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
          {name}
          <input className="rounded border px-2 py-1" value={value}
            placeholder="À compléter" onChange={(event) => setDraft({ ...draft, [name]: event.target.value })} />
        </label>
      ))}
      <button className="rounded border px-3 py-1" type="submit">Enregistrer les corrections</button>
    </form>
  );
}
