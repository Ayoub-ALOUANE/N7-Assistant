import type { ChatResponse, ExtractionResult, Procedure, Report } from "./types";

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${url}`, init);
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail ?? `Erreur ${response.status}`);
  }
  return response.json() as Promise<T>;
}

const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  procedures: () => request<Procedure[]>("/procedures"),
  createApplication: (procedure_id: string) =>
    request<{ id: string }>("/applications", json({ procedure_id })),
  upload: (id: string, file: File, documentType?: string) => {
    const data = new FormData();
    data.append("file", file);
    if (documentType) data.append("document_type", documentType);
    return request<ExtractionResult>(`/applications/${id}/documents`, {
      method: "POST",
      body: data,
    });
  },
  updateDocumentFields: (applicationId: string, documentId: string, fields: Record<string, string>) =>
    request<{ document: ExtractionResult; report: Report }>(
      `/applications/${applicationId}/documents/${documentId}/fields`,
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ fields }),
      },
    ),
  report: (id: string) => request<Report>(`/applications/${id}/report`),
  approve: (id: string, reviewer: string) =>
    request<Report>(`/applications/${id}/approve`, json({ reviewer })),
  chat: (procedure_id: string, application_id: string, question: string) =>
    request<ChatResponse>("/chat", json({ procedure_id, application_id, question })),
  chatStream: async (
    procedure_id: string,
    application_id: string,
    question: string,
    onToken: (partial: string) => void,
  ): Promise<ChatResponse> => {
    const response = await fetch("/api/chat/stream", json({ procedure_id, application_id, question }));
    if (!response.ok || !response.body) {
      const body = await response.json().catch(() => ({}));
      throw new Error(body.detail ?? `Erreur ${response.status}`);
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let full = "";
    let finalReply: ChatResponse | null = null;

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let idx = buffer.indexOf("\n");
      while (idx !== -1) {
        const line = buffer.slice(0, idx).trim();
        buffer = buffer.slice(idx + 1);
        if (line) {
          const ev = JSON.parse(line);
          if (ev.type === "token") {
            full += ev.text;
            onToken(full);
          } else if (ev.type === "done") {
            finalReply = { answer: ev.answer, citations: ev.citations ?? [] };
          }
        }
        idx = buffer.indexOf("\n");
      }
    }
    return finalReply ?? { answer: full, citations: [] };
  },
};
