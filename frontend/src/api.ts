import type {
  Application,
  ChatResponse,
  ExtractionResult,
  LoginResponse,
  Procedure,
  Report,
  User,
} from "./types";

let authToken: string | null = null;
let onUnauthorized: (() => void) | null = null;

export function setAuthToken(token: string | null) {
  authToken = token;
}

export function setUnauthorizedHandler(handler: (() => void) | null) {
  onUnauthorized = handler;
}

export function withAuth(headers?: HeadersInit): Headers {
  const result = new Headers(headers);
  if (authToken) result.set("Authorization", `Bearer ${authToken}`);
  return result;
}

function errorDetail(body: unknown, status: number): string {
  if (body && typeof body === "object" && "detail" in body) {
    const detail = (body as { detail: unknown }).detail;
    if (typeof detail === "string") return detail;
  }
  return `Erreur ${status}`;
}

async function request<T>(url: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`/api${url}`, { ...init, headers: withAuth(init.headers) });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    if (response.status === 401 && authToken && url !== "/auth/login") onUnauthorized?.();
    throw new Error(errorDetail(body, response.status));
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
  demoLogin: () => request<LoginResponse>("/auth/demo", { method: "POST" }),
  login: (username: string, password: string, demo_token?: string) =>
    request<LoginResponse>("/auth/login", json({ username, password, demo_token })),
  register: (username: string, display_name: string, password: string, demo_token?: string) =>
    request<LoginResponse>("/auth/register", json({ username, display_name, password, demo_token })),
  me: () => request<User>("/auth/me"),
  logout: () => request<void>("/auth/logout", { method: "POST" }),
  procedures: () => request<Procedure[]>("/procedures"),
  applications: () => request<Application[]>("/applications"),
  application: (id: string) => request<Application>(`/applications/${id}`),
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
  updateForm: (id: string, form_overrides: Record<string, string | null>) =>
    request<unknown>(`/applications/${id}`, {
      ...json({ form_overrides }), method: "PATCH",
    }),
  removeDocument: (id: string, documentId: string) =>
    request<void>(`/applications/${id}/documents/${documentId}`, { method: "DELETE" }),
  deleteApplication: (id: string) =>
    request<void>(`/applications/${id}`, { method: "DELETE" }),
  approve: (id: string) =>
    request<Report>(`/applications/${id}/approve`, json({})),
  block: (id: string, reason: string) =>
    request<Report>(`/applications/${id}/block`, json({ reason })),
  reopen: (id: string) => request<Report>(`/applications/${id}/reopen`, { method: "POST" }),
  documentFile: async (applicationId: string, documentId: string): Promise<{ url: string; mime: string }> => {
    const response = await fetch(
      `/api/applications/${applicationId}/documents/${documentId}/file`,
      { headers: withAuth() },
    );
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      if (response.status === 401 && authToken) onUnauthorized?.();
      throw new Error(errorDetail(body, response.status));
    }
    const blob = await response.blob();
    return { url: URL.createObjectURL(blob), mime: blob.type || response.headers.get("content-type") || "" };
  },
  exportFile: async (id: string, format: "pdf" | "json") => {
    const response = await fetch(`/api/applications/${id}/export?format=${format}`, {
      headers: withAuth(),
    });
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      if (response.status === 401) onUnauthorized?.();
      throw new Error(errorDetail(body, response.status));
    }
    return response.blob();
  },
  chat: (procedure_id: string, application_id: string, question: string) =>
    request<ChatResponse>("/chat", json({ procedure_id, application_id, question })),
  chatStream: async (
    procedure_id: string,
    application_id: string,
    question: string,
    onToken: (partial: string) => void,
  ): Promise<ChatResponse> => {
    const init = json({ procedure_id, application_id, question });
    const response = await fetch("/api/chat/stream", {
      ...init,
      headers: withAuth(init.headers),
    });
    if (!response.ok || !response.body) {
      const body = await response.json().catch(() => ({}));
      if (response.status === 401 && authToken) onUnauthorized?.();
      throw new Error(errorDetail(body, response.status));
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
