export type ConversationRole = "user" | "assistant" | "reasoning";

export type ConversationMessage = {
  id: string;
  role: ConversationRole;
  content: string;
};

export type Conversation = {
  id: string;
  title: string;
  messages: ConversationMessage[];
  created_at: string;
  updated_at: string;
};

export type ConversationSummary = {
  id: string;
  title: string;
  message_count: number;
  created_at: string;
  updated_at: string;
};

export type PublicConfig = {
  app_name: string;
  model: string;
  credentials: Record<string, boolean>;
};

export type Health = {
  status: "ok" | "degraded";
  services: Record<string, string>;
};

export type RuntimeSettings = {
  main_model_base_url: string;
  main_model_id: string;
  credentials: Record<string, boolean>;
};

export type RuntimeSettingsUpdate = Omit<RuntimeSettings, "credentials"> & {
  main_model_api_key?: string | null;
};

export type ConnectionTestResult = {
  component: "main_model";
  ok: boolean;
  message: string;
  latency_ms: number;
};

export type ParsedFile = {
  id: string;
  name: string;
  kind: "pdf" | "docx" | "pptx" | "xlsx" | "html" | "text";
  size: number;
  char_count: number;
  truncated: boolean;
  text: string;
  path: string;
  download_url: string;
};

export type WorkspaceFile = {
  name: string;
  path: string;
  kind: "pdf" | "docx" | "pptx" | "xlsx" | "html" | "text";
  size: number;
  modified_at: string;
  download_url: string;
};
