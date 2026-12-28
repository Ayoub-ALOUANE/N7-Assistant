import { useState } from "react";

import type { ExtractionResult, Issue } from "../types";

export interface LoadedDocument {
  result: ExtractionResult;
  url: string | null; // local preview, null for documents reloaded from the server
}

interface Props {
  documents: LoadedDocument[];
  issues: Issue[];
  onRemove?: (documentId: string) => void;
}

export default function DocumentViewer({ documents, issues, onRemove }: Props) {
  if (documents.length === 0) {
    return <p className="text-slate-500">Aucun document importé.</p>;
  }
  return (
    <div className="space-y-4">
      {documents.map((document) => (
        <Card key={document.result.document_id} {...document} issues={issues} onRemove={onRemove} />
      ))}
    </div>
  );
}

function Card({ result, url, issues, onRemove }: LoadedDocument & { issues: Issue[]; onRemove?: (id: string) => void }) {
  const [selected, setSelected] = useState("");
  const problems = issues.filter((issue) => issue.document_type === result.document_type);
  const box = result.fields[selected]?.box;

  return (
    <article className="rounded-lg border p-3">
      <h3 className="font-semibold">
        {result.document_type} · {Math.round(result.confidence * 100)} %
      </h3>
      <p className="text-sm text-slate-500">{result.filename}</p>
      {onRemove && (
        <button type="button" className="text-sm underline" onClick={() => onRemove(result.document_id)}>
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
      <ul className="text-sm">
        {Object.entries(result.fields).map(([name, field]) => (
          <li key={name}>
            <button
              type="button"
              onClick={() => setSelected(selected === name ? "" : name)}
              aria-pressed={selected === name}
              className={`grid w-full grid-cols-2 rounded text-left ${selected === name ? "bg-amber-100" : ""}`}
            >
              <span className="text-slate-500">{name}</span>
              <span>{field.value}</span>
            </button>
          </li>
        ))}
      </ul>
      {problems.map((issue, index) => (
        <p key={index} className="text-sm text-red-700">{issue.message}</p>
      ))}
      {result.warnings.map((warning) => (
        <p key={warning} className="text-sm text-amber-700">{warning}</p>
      ))}
    </article>
  );
}
