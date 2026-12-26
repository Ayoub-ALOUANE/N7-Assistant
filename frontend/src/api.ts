import type { ChatResponse, ExtractionResult, Procedure, Report } from "./types";

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${url}`, init);
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail ?? `Erreur ${response.status}`);
  }
  if (response.status === 204) return undefined as T;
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
  upload: (id: string, file: File) => {
    const data = new FormData();
    data.append("file", file);
    return request<ExtractionResult>(`/applications/${id}/documents`, {
      method: "POST",
      body: data,
    });
  },
  report: (id: string) => request<Report>(`/applications/${id}/report`),
  updateForm: (id: string, form_overrides: Record<string, string | null>) =>
    request<unknown>(`/applications/${id}`, {
      ...json({ form_overrides }), method: "PATCH",
    }),
  removeDocument: (id: string, documentId: string) =>
    request<void>(`/applications/${id}/documents/${documentId}`, { method: "DELETE" }),
  approve: (id: string, reviewer: string) =>
    request<Report>(`/applications/${id}/approve`, json({ reviewer })),
  chat: (procedure_id: string, application_id: string, question: string) =>
    request<ChatResponse>("/chat", json({ procedure_id, application_id, question })),
};
