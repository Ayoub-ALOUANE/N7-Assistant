import type { ExtractionResult } from "../types";

export interface LoadedDocument {
  result: ExtractionResult;
  url: string; // local preview, the file never comes back from the server
}

export default function DocumentViewer({ documents }: { documents: LoadedDocument[] }) {
  if (documents.length === 0) {
    return <p className="text-slate-500">Aucun document importé.</p>;
  }
  return (
    <div className="space-y-4">
      {documents.map(({ result, url }) => (
        <article key={result.document_id} className="rounded-lg border p-3">
          <h3 className="font-semibold">
            {result.document_type} · {Math.round(result.confidence * 100)} %
          </h3>
          <p className="text-sm text-slate-500">{result.filename}</p>
          {/\.(png|jpe?g)$/i.test(result.filename) ? (
            <img src={url} alt={result.filename} className="my-2 max-h-48" />
          ) : (
            <iframe src={url} title={result.filename} className="my-2 h-40 w-full border" />
          )}
          <dl className="grid grid-cols-2 text-sm">
            {Object.entries(result.fields).map(([name, field]) => (
              <div key={name} className="contents">
                <dt className="text-slate-500">{name}</dt>
                <dd>{field.value}</dd>
              </div>
            ))}
          </dl>
          {result.warnings.map((warning) => (
            <p key={warning} className="text-sm text-amber-700">{warning}</p>
          ))}
        </article>
      ))}
    </div>
  );
}
