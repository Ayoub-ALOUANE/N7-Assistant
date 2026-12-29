import { useEffect, useState } from "react";

import type { ExtractionResult, Issue } from "../types";

const DOCUMENT_TYPES = [
  { value: "CIN", label: "Carte d'identité (CIN)" },
  { value: "CERTIFICAT_SCOLARITE", label: "Certificat de scolarité" },
  { value: "ATTESTATION_REVENUS", label: "Attestation de revenus" },
  { value: "RELEVE_NOTES", label: "Relevé de notes" },
  { value: "DIPLOME", label: "Diplôme" },
  { value: "CONVENTION_STAGE", label: "Convention de stage" },
  { value: "UNKNOWN", label: "Non reconnu" },
];

const EXPECTED_FIELDS: Record<string, string[]> = {
  CIN: ["nom", "prenom", "date_naissance", "numero_cin"],
  CERTIFICAT_SCOLARITE: ["nom", "prenom", "etablissement"],
  ATTESTATION_REVENUS: ["nom", "prenom", "revenu_annuel", "date_emission"],
  RELEVE_NOTES: ["nom", "prenom", "moyenne"],
  DIPLOME: ["nom", "prenom", "intitule_diplome"],
  CONVENTION_STAGE: ["nom", "prenom", "entreprise"],
};

const DOCUMENT_TYPE_LABELS: Record<string, string> = Object.fromEntries(
  DOCUMENT_TYPES.map((t) => [t.value, t.label]),
);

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

export interface LoadedDocument {
  result: ExtractionResult;
  url: string | null; // local preview, null for documents reloaded from the server
  file?: File;
}

interface Props {
  documents: LoadedDocument[];
  issues: Issue[];
  onChangeType?: (doc: LoadedDocument, chosenType: string) => void;
  onSaveFields?: (documentId: string, fields: Record<string, string>) => Promise<void> | void;
  onRemove?: (documentId: string) => void;
  hideRawOcr?: boolean;
}

export default function DocumentViewer({
  documents,
  issues,
  onChangeType,
  onSaveFields,
  onRemove,
  hideRawOcr = false,
}: Props) {
  if (documents.length === 0) {
    return <p className="text-sm text-slate-500">Aucun document importé pour le moment.</p>;
  }
  return (
    <div className="space-y-4">
      {documents.map((document) => (
        <Card
          key={document.result.document_id}
          document={document}
          issues={issues}
          onChangeType={onChangeType}
          onSaveFields={onSaveFields}
          onRemove={onRemove}
          hideRawOcr={hideRawOcr}
        />
      ))}
    </div>
  );
}

function Card({
  document,
  issues,
  onChangeType,
  onSaveFields,
  onRemove,
  hideRawOcr,
}: {
  document: LoadedDocument;
  issues: Issue[];
  onChangeType?: (doc: LoadedDocument, chosenType: string) => void;
  onSaveFields?: (documentId: string, fields: Record<string, string>) => Promise<void> | void;
  onRemove?: (documentId: string) => void;
  hideRawOcr: boolean;
}) {
  const { result, url } = document;
  const [selected, setSelected] = useState("");
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);

  const fieldNames = Array.from(
    new Set([...(EXPECTED_FIELDS[result.document_type] ?? []), ...Object.keys(result.fields)]),
  );

  useEffect(() => {
    const next: Record<string, string> = {};
    for (const name of fieldNames) {
      next[name] = result.fields[name]?.value ?? "";
    }
    setDraft(next);
  }, [result]);
  const problems = issues.filter((issue) => issue.document_type === result.document_type);
  const problemTexts = new Set(problems.map((p) => p.message));
  const extraWarnings = result.warnings.filter(
    (w) => !problemTexts.has(w) && !problemTexts.has(`${result.filename} : ${w}`),
  );
  const box = result.fields[selected]?.box;

  return (
    <article className="rounded-2xl border border-slate-200 bg-slate-50/50 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="font-bold text-slate-900">
            {DOCUMENT_TYPE_LABELS[result.document_type] ?? result.document_type}
          </h3>
          <p className="text-xs text-slate-500">{result.filename}</p>
        </div>
        {onChangeType && document.file && (
          <select
            aria-label="Type de document"
            value={result.document_type}
            onChange={(e) => onChangeType(document, e.target.value)}
            className="rounded-xl border border-slate-300 bg-white px-2.5 py-1 text-sm"
          >
            {DOCUMENT_TYPES.map((t) => (
              <option key={t.value} value={t.value}>{t.label}</option>
            ))}
          </select>
        )}
      </div>
      {onRemove && (
        <button type="button" className="mt-1 text-xs text-red-700 underline" onClick={() => onRemove(result.document_id)}>
          Retirer ce document
        </button>
      )}
      {url ? (
        /\.(png|jpe?g)$/i.test(result.filename) ? (
          <div className="relative my-2">
            <img src={url} alt={result.filename} className="w-full border" />
            {box && (
              <div
                className="pointer-events-none absolute rounded border-2 border-amber-500 bg-amber-300/30"
                style={{
                  left: `${box[0] * 100}%`,
                  top: `${box[1] * 100}%`,
                  width: `${(box[2] - box[0]) * 100}%`,
                  height: `${(box[3] - box[1]) * 100}%`,
                }}
              />
            )}
          </div>
        ) : (
          <iframe src={url} title={result.filename} className="my-2 h-40 w-full border" />
        )
      ) : (
        <p className="my-2 text-sm text-slate-500">
          Aperçu indisponible : le fichier original n'est pas conservé.
        </p>
      )}
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          if (!onSaveFields) return;
          setSaving(true);
          try {
            await onSaveFields(result.document_id, draft);
          } finally {
            setSaving(false);
          }
        }}
        className="space-y-1.5 text-sm"
      >
        {fieldNames.map((name) => {
          const field = result.fields[name];
          const needsCheck = field && (field.needs_verification || field.confidence < 0.6);
          return (
            <div key={name} className={`grid grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)] items-center gap-2 rounded p-1 ${selected === name ? "bg-amber-50" : ""}`}>
              <button
                type="button"
                onClick={() => setSelected(selected === name ? "" : name)}
                aria-pressed={selected === name}
                className="text-left text-slate-700"
              >
                {FIELD_LABELS[name] ?? name}
                {needsCheck && (
                  <span className="ml-1.5 rounded bg-amber-100 px-1.5 py-0.5 text-xs font-semibold text-amber-800">à vérifier</span>
                )}
              </button>
              <input
                aria-label={name}
                value={draft[name] ?? ""}
                onFocus={() => setSelected(name)}
                onChange={(e) => setDraft((prev) => ({ ...prev, [name]: e.target.value }))}
                placeholder="À compléter"
                className="min-w-0 rounded border border-slate-300 px-2 py-0.5 text-sm"
              />
            </div>
          );
        })}
        {onSaveFields && fieldNames.length > 0 && (
          <div className="flex flex-wrap gap-2 pt-1">
            <button type="submit" disabled={saving} className="rounded bg-teal-700 px-3 py-1 text-xs font-semibold text-white">
              {saving ? "Enregistrement…" : "Enregistrer les champs"}
            </button>
            {fieldNames.includes("nom") && fieldNames.includes("prenom") && (
              <button
                type="button"
                disabled={saving}
                onClick={async () => {
                  const swapped = { ...draft, nom: draft.prenom ?? "", prenom: draft.nom ?? "" };
                  setDraft(swapped);
                  setSaving(true);
                  try {
                    await onSaveFields(result.document_id, swapped);
                  } finally {
                    setSaving(false);
                  }
                }}
                className="rounded border border-slate-300 bg-white px-3 py-1 text-xs font-semibold text-slate-700"
              >
                ⇄ Inverser Nom / Prénom
              </button>
            )}
          </div>
        )}
      </form>
      {problems.map((issue, index) => (
        <p key={index} className="text-sm text-red-700">{issue.message}</p>
      ))}
      {extraWarnings.map((warning) => (
        <p key={warning} className="text-sm text-amber-700">{warning}</p>
      ))}
      {!hideRawOcr && result.ocr_text && (
        <details className="mt-2 text-xs text-slate-600">
          <summary className="cursor-pointer font-semibold">Texte brut lu (OCR)</summary>
          <pre className="mt-1 max-h-32 overflow-auto whitespace-pre-wrap rounded bg-slate-50 p-2">{result.ocr_text}</pre>
        </details>
      )}
    </article>
  );
}
