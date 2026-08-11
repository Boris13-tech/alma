const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api";

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${BASE}${path}`, {
    ...init,
    credentials: "include",
    headers: { "Content-Type": "application/json", ...(init.headers ?? {}) },
  });
  if (response.status === 204) return undefined as T;
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new ApiError(payload.detail ?? "La demande n'a pas abouti.", response.status);
  }
  return payload as T;
}

export const api = {
  get: <T,>(path: string) => request<T>(path),
  post: <T,>(path: string, body?: unknown) =>
    request<T>(path, { method: "POST", body: body ? JSON.stringify(body) : undefined }),
  patch: <T,>(path: string, body?: unknown) =>
    request<T>(path, { method: "PATCH", body: body ? JSON.stringify(body) : undefined }),
  delete: (path: string) => request<void>(path, { method: "DELETE" }),
};

export type Profil = {
  id: string;
  display_name: string;
  autonomy_level: "prudent" | "equilibre" | "autonome";
  memory_enabled: boolean;
  voice_replies: boolean;
  timezone: string;
};

export type ActionEnAttente = { id: string; tool: string; summary: string; risk: string };

export type ReponseAgent = {
  reply: string;
  conversation_id: string;
  actions: { tool: string; status: string; message: string }[];
  pending: ActionEnAttente[];
};

export type Tache = {
  id: string;
  title: string;
  due_at: string | null;
  priority: string;
  status: string;
  category: string;
};

export type Course = {
  id: string;
  name: string;
  quantity: number;
  unit: string | null;
  category: string;
  purchased: boolean;
};

export type Evenement = { id: string; title: string; start_at: string; end_at: string; location: string | null };
export type Souvenir = { id: string; key: string; value: string; category: string; enabled: boolean };
export type Depense = { id: string; amount: number; currency: string; category: string; label: string | null; occurred_at: string };
export type Revision = { id: string; topic: string; start_at: string; end_at: string };

export type PlanDuJour = {
  summary: string;
  events: { title: string; start_at: string; location: string | null }[];
  tasks: { title: string; due_at: string | null }[];
  reminders: { message: string; trigger_at: string }[];
  study_sessions: { topic: string; start_at: string }[];
  shopping_pending: number;
};

export function heure(iso: string | null): string {
  if (!iso) return "";
  return new Date(iso).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
}

export function jourEtHeure(iso: string | null): string {
  if (!iso) return "Sans date";
  return new Date(iso).toLocaleString("fr-FR", {
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}
