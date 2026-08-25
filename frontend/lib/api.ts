import type {
  ConnectionTestResult,
  Conversation,
  ConversationMessage,
  ConversationSummary,
  Health,
  ParsedFile,
  PublicConfig,
  RuntimeSettings,
  RuntimeSettingsUpdate,
  WorkspaceFile,
} from "@/lib/types";

async function parseError(response: Response): Promise<string> {
  try {
    const payload = (await response.json()) as { detail?: string };
    return payload.detail ?? `请求失败（${response.status}）`;
  } catch {
    return `请求失败（${response.status}）`;
  }
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, { ...init, cache: "no-store" });
  if (!response.ok) throw new Error(await parseError(response));
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

function json(body: unknown): RequestInit {
  return { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

const base = (conversationId: string) =>
  `/backend/conversations/${encodeURIComponent(conversationId)}`;

export const systemApi = {
  config: () => request<PublicConfig>("/backend/config"),
  health: () => request<Health>("/backend/health"),
  settings: () => request<RuntimeSettings>("/backend/settings"),
  saveSettings: (settings: RuntimeSettingsUpdate) =>
    request<RuntimeSettings>("/backend/settings", { method: "PUT", ...json(settings) }),
  testComponent: (component: ConnectionTestResult["component"]) =>
    request<ConnectionTestResult>(`/backend/settings/test/${component}`, { method: "POST" }),
};

export const conversationApi = {
  list: () => request<ConversationSummary[]>("/backend/conversations"),
  create: (title = "新对话") =>
    request<Conversation>("/backend/conversations", { method: "POST", ...json({ title }) }),
  get: (conversationId: string) => request<Conversation>(base(conversationId)),
  update: (
    conversationId: string,
    patch: { title?: string; messages?: ConversationMessage[] }
  ) => request<Conversation>(base(conversationId), { method: "PUT", ...json(patch) }),
  remove: (conversationId: string) =>
    request<void>(base(conversationId), { method: "DELETE" }),
};

export const fileApi = {
  upload: (conversationId: string, files: File[]) => {
    const form = new FormData();
    files.forEach((file) => form.append("files", file));
    return request<ParsedFile[]>(
      `/backend/files/upload/${encodeURIComponent(conversationId)}`,
      { method: "POST", body: form }
    );
  },
  list: (conversationId: string) =>
    request<WorkspaceFile[]>(
      `/backend/workspaces/${encodeURIComponent(conversationId)}/files`
    ),
};
