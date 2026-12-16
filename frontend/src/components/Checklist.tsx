import type { Report } from "../types";

interface Props {
  report: Report;
  applicationId: string;
  onApprove: (reviewer: string) => void;
}

export default function Checklist({ report, applicationId, onApprove }: Props) {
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
