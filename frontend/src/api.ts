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

function withAuth(headers?: HeadersInit): Headers {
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
  login: (username: string, password: string) =>
    request<LoginResponse>("/auth/login", json({ username, password })),
  me: () => request<User>("/auth/me"),
  logout: () => request<void>("/auth/logout", { method: "POST" }),
  procedures: () => request<Procedure[]>("/procedures"),
  applications: () => request<Application[]>("/applications"),
  application: (id: string) => request<Application>(`/applications/${id}`),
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
  deleteApplication: (id: string) =>
    request<void>(`/applications/${id}`, { method: "DELETE" }),
  approve: (id: string) =>
    request<Report>(`/applications/${id}/approve`, json({})),
  block: (id: string, reason: string) =>
    request<Report>(`/applications/${id}/block`, json({ reason })),
  reopen: (id: string) => request<Report>(`/applications/${id}/reopen`, { method: "POST" }),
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
};
