import type { User } from "./types";

const SESSION_KEY = "n7-demo-session";

export interface Session {
  token: string;
  user: User;
}

export function readSession(): Session | null {
  try {
    const raw = localStorage.getItem(SESSION_KEY);
    if (!raw) return null;
    const value: unknown = JSON.parse(raw);
    if (!value || typeof value !== "object") return null;
    const { token, user } = value as Partial<Session>;
    if (typeof token !== "string" || !user || typeof user !== "object") return null;
    if (typeof user.username !== "string" || typeof user.display_name !== "string") return null;
    if (user.role !== "student" && user.role !== "validator") return null;
    return {
      token,
      user: {
        username: user.username,
        display_name: user.display_name,
        role: user.role,
        is_demo: Boolean(user.is_demo),
      },
    };
  } catch {
    return null;
  }
}

export function saveSession(session: Session | null) {
  try {
    if (session) localStorage.setItem(SESSION_KEY, JSON.stringify(session));
    else localStorage.removeItem(SESSION_KEY);
  } catch {
    // The current tab still works if storage is unavailable.
  }
}
