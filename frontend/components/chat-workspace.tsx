"use client";

import {
  UseAgentUpdate,
  useAgent,
  useCopilotKit,
} from "@copilotkit/react-core/v2";
import {
  BrainCircuit,
  Check,
  Download,
  FileText,
  FolderOpen,
  LoaderCircle,
  Menu,
  MessageSquarePlus,
  MessageSquareText,
  Paperclip,
  Pencil,
  RefreshCw,
  Send,
  Settings2,
  Sparkles,
  Square,
  Trash2,
  X,
} from "lucide-react";
import Link from "next/link";
import { KeyboardEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";

import { MarkdownMessage } from "@/components/markdown-message";
import { conversationApi, fileApi, systemApi } from "@/lib/api";
import type {
  ConversationMessage,
  ConversationSummary,
  Health,
  ParsedFile,
  PublicConfig,
  WorkspaceFile,
} from "@/lib/types";

type Toast = { kind: "success" | "error"; message: string } | null;
type AgentMessage = { id?: string; role?: string; content?: unknown };
type TimelineEntry = {
  message: AgentMessage;
  index: number;
  content: string;
  reasoning: string;
  files: string[];
};

const MAX_ATTACHMENTS = 6;
const ATTACHMENT_MARKER = "\n\n【附件】";
const DEFAULT_ATTACHMENT_QUESTION = "请检查这些文件，并告诉我可以如何处理。";

const STARTERS = [
  "创建一份专业的中文项目周报 Word 文档。",
  "制作一套 8 页的产品季度复盘演示文稿。",
  "生成一个带公式、条件格式和图表的预算 Excel 模板。",
  "把我上传的几份 PDF 合并，并添加统一页码。",
];

function extractText(content: unknown): string {
  if (typeof content === "string") return content;
  if (Array.isArray(content)) {
    return content
      .map((part) => {
        if (typeof part === "string") return part;
        if (part && typeof part === "object" && "text" in part) return String(part.text ?? "");
        return "";
      })
      .join("");
  }
  if (content && typeof content === "object" && "text" in content) {
    return String((content as { text?: unknown }).text ?? "");
  }
  return "";
}

function persistableMessages(messages: readonly AgentMessage[]): ConversationMessage[] {
  return messages
    .filter(
      (message) =>
        message.role === "user" ||
        message.role === "assistant" ||
        message.role === "reasoning"
    )
    .map((message) => ({
      id: message.id ?? crypto.randomUUID(),
      role: message.role as ConversationMessage["role"],
      content: extractText(message.content),
    }))
    .filter((message) => message.content.trim());
}

// Attachments are injected into the user message as a marked block; keep the bubble readable
// by showing only the typed question plus small file chips.
function splitAttachmentParts(content: string): { text: string; files: string[] } {
  const index = content.indexOf(ATTACHMENT_MARKER);
  if (index < 0) return { text: content, files: [] };
  const text = content.slice(0, index).trim();
  const tail = content.slice(index + ATTACHMENT_MARKER.length);
  const files = [...tail.matchAll(/【附件\d+：([^】]+)】/g)].map((match) => match[1]);
  return { text, files };
}

function buildAttachmentBlock(attachments: ParsedFile[]): string {
  if (!attachments.length) return "";
  const blocks = attachments.map(
    (file, index) =>
      `【附件${index + 1}：${file.name}】\n工作区路径：${file.path}\n下载地址：${file.download_url}`
  );
  return `\n\n【附件】以下文件已保存到当前对话工作区。先调用工作区工具确认并读取，不要猜测内容：\n\n${blocks.join("\n\n")}`;
}

function formatSize(bytes: number): string {
  return bytes >= 1024 * 1024
    ? `${(bytes / 1024 / 1024).toFixed(1)} MB`
    : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

function formatModified(value: string): string {
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}

export function ChatWorkspace() {
  const { copilotkit } = useCopilotKit();
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [currentConversationId, setCurrentConversationId] = useState<string | null>(null);
  const [config, setConfig] = useState<PublicConfig | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [prompt, setPrompt] = useState("");
  const [attachments, setAttachments] = useState<ParsedFile[]>([]);
  const [workspaceFiles, setWorkspaceFiles] = useState<WorkspaceFile[]>([]);
  const [refreshingFiles, setRefreshingFiles] = useState(false);
  const [parsingFiles, setParsingFiles] = useState(false);
  const [loading, setLoading] = useState(true);
  const [toast, setToast] = useState<Toast>(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const threadRef = useRef<HTMLDivElement | null>(null);
  const runningRef = useRef(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const { agent, isReady } = useAgent({
    agentId: `wenshu_agent_${currentConversationId ?? "bootstrap"}`,
    runtimeAgentId: "wenshu_agent",
    threadId: currentConversationId ?? "wenshu-bootstrap",
    updates: [UseAgentUpdate.OnMessagesChanged, UseAgentUpdate.OnRunStatusChanged],
    throttleMs: 45,
  });
  type AgentMessageList = Parameters<typeof agent.setMessages>[0];

  const notify = useCallback((kind: "success" | "error", message: string) => {
    setToast({ kind, message });
    window.setTimeout(() => setToast(null), 4200);
  }, []);

  const refreshWorkspaceFiles = useCallback(
    async (conversationId: string, showSpinner = false) => {
      if (showSpinner) setRefreshingFiles(true);
      try {
        setWorkspaceFiles(await fileApi.list(conversationId));
      } catch (error) {
        if (showSpinner) {
          notify("error", error instanceof Error ? error.message : "工作区文件加载失败");
        }
      } finally {
        if (showSpinner) setRefreshingFiles(false);
      }
    },
    [notify]
  );

  const currentConversation = useMemo(
    () => conversations.find((item) => item.id === currentConversationId) ?? null,
    [conversations, currentConversationId]
  );

  // Reasoning messages stream in ahead of each answer; pair them with the assistant message
  // that follows so the thinking process can be shown as a collapsible block. A trailing,
  // still-open reasoning session while the agent is running becomes a live pseudo entry.
  const timeline = useMemo<TimelineEntry[]>(() => {
    const entries: TimelineEntry[] = [];
    let pendingReasoning = "";
    (agent.messages as AgentMessage[]).forEach((message, index) => {
      if (message.role === "reasoning") {
        pendingReasoning += extractText(message.content);
        return;
      }
      if (message.role === "user") {
        pendingReasoning = "";
        const raw = extractText(message.content).trim();
        if (raw) {
          const { text, files } = splitAttachmentParts(raw);
          entries.push({ message, index, content: text, reasoning: "", files });
        }
        return;
      }
      if (message.role === "assistant") {
        const content = extractText(message.content).trim();
        if (content) {
          entries.push({ message, index, content, reasoning: pendingReasoning, files: [] });
          pendingReasoning = "";
        }
      }
    });
    if (agent.isRunning && pendingReasoning) {
      entries.push({ message: { role: "assistant" }, index: -1, content: "", reasoning: pendingReasoning, files: [] });
    }
    return entries;
  }, [agent.messages, agent.isRunning]);

  useEffect(() => {
    let active = true;
    async function bootstrap() {
      try {
        const [configData, healthData, existing] = await Promise.all([
          systemApi.config(),
          systemApi.health(),
          conversationApi.list(),
        ]);
        if (!active) return;
        setConfig(configData);
        setHealth(healthData);
        if (existing.length) {
          setConversations(existing);
          setCurrentConversationId(existing[0].id);
          return;
        }
        const created = await conversationApi.create();
        if (!active) return;
        setConversations([
          {
            id: created.id,
            title: created.title,
            message_count: 0,
            created_at: created.created_at,
            updated_at: created.updated_at,
          },
        ]);
        setCurrentConversationId(created.id);
      } catch (error) {
        if (!active) return;
        notify("error", error instanceof Error ? error.message : "工作台初始化失败");
      } finally {
        if (active) setLoading(false);
      }
    }
    void bootstrap();
    return () => {
      active = false;
    };
  }, [notify]);

  useEffect(() => {
    if (!currentConversationId) return;
    let active = true;
    async function loadMessages(conversationId: string) {
      try {
        const conversation = await conversationApi.get(conversationId);
        if (!active) return;
        agent.setMessages(conversation.messages as AgentMessageList);
      } catch {
        if (active) agent.setMessages([] as AgentMessageList);
      }
    }
    void loadMessages(currentConversationId);
    return () => {
      active = false;
    };
  }, [agent, currentConversationId]);

  useEffect(() => {
    if (!currentConversationId) return;
    let active = true;
    void fileApi
      .list(currentConversationId)
      .then((files) => {
        if (active) setWorkspaceFiles(files);
      })
      .catch(() => {
        if (active) setWorkspaceFiles([]);
      });
    return () => {
      active = false;
    };
  }, [currentConversationId]);

  useEffect(() => {
    if (!currentConversationId || !agent.isRunning) return;
    const timer = window.setInterval(() => {
      void refreshWorkspaceFiles(currentConversationId);
    }, 1800);
    return () => window.clearInterval(timer);
  }, [agent.isRunning, currentConversationId, refreshWorkspaceFiles]);

  useEffect(() => {
    const node = threadRef.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, [agent.messages, agent.isRunning]);

  useEffect(() => {
    runningRef.current = agent.isRunning;
  }, [agent.isRunning]);

  useEffect(() => {
    return () => {
      if (runningRef.current) agent.abortRun();
    };
  }, [agent]);

  async function createConversation() {
    try {
      const created = await conversationApi.create();
      setConversations((items) => [
        {
          id: created.id,
          title: created.title,
          message_count: 0,
          created_at: created.created_at,
          updated_at: created.updated_at,
        },
        ...items,
      ]);
      setCurrentConversationId(created.id);
      setPrompt("");
      setSidebarOpen(false);
    } catch (error) {
      notify("error", error instanceof Error ? error.message : "新建对话失败");
    }
  }

  async function renameConversation(conversation: ConversationSummary) {
    const title = window.prompt("对话名称", conversation.title)?.trim();
    if (!title || title === conversation.title) return;
    try {
      await conversationApi.update(conversation.id, { title });
      setConversations((items) =>
        items.map((item) => (item.id === conversation.id ? { ...item, title } : item))
      );
    } catch (error) {
      notify("error", error instanceof Error ? error.message : "重命名失败");
    }
  }

  async function deleteConversation(conversation: ConversationSummary) {
    if (!window.confirm(`删除对话“${conversation.title}”？对话历史与工作区文件都会被清除。`)) return;
    try {
      await conversationApi.remove(conversation.id);
      const remaining = conversations.filter((item) => item.id !== conversation.id);
      setConversations(remaining);
      if (currentConversationId === conversation.id) {
        if (remaining.length) {
          setCurrentConversationId(remaining[0].id);
        } else {
          await createConversation();
        }
      }
    } catch (error) {
      notify("error", error instanceof Error ? error.message : "删除失败");
    }
  }

  async function attachFiles(fileList: FileList | null) {
    if (!fileList || !fileList.length || !currentConversationId) return;
    setParsingFiles(true);
    try {
      const selected = Array.from(fileList).slice(0, MAX_ATTACHMENTS);
      const parsed = await fileApi.upload(currentConversationId, selected);
      setAttachments((items) => [...items, ...parsed].slice(0, MAX_ATTACHMENTS));
      await refreshWorkspaceFiles(currentConversationId);
      if (selected.length + attachments.length > MAX_ATTACHMENTS) {
        notify("error", `一次最多附加 ${MAX_ATTACHMENTS} 个文件，已保留最新上传的`);
      }
    } catch (error) {
      notify("error", error instanceof Error ? error.message : "文件上传失败");
    } finally {
      setParsingFiles(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  }

  function removeAttachment(fileId: string) {
    setAttachments((items) => items.filter((file) => file.id !== fileId));
  }

  async function submitPrompt(text?: string) {
    const attachmentsForSend = [...attachments];
    const question = (text ?? prompt).trim() || (attachmentsForSend.length ? DEFAULT_ATTACHMENT_QUESTION : "");
    if (!question || agent.isRunning || !currentConversationId) return;
    if (!isReady) {
      notify("error", "AG-UI 智能体仍在连接，请稍后重试。");
      return;
    }
    const conversationId = currentConversationId;
    const nextTitle =
      currentConversation && currentConversation.title === "新对话"
        ? question.replace(/[#*`]/g, "").slice(0, 24)
        : currentConversation?.title;

    setPrompt("");
    setAttachments([]);
    agent.addMessage({
      id: crypto.randomUUID(),
      role: "user",
      content: question + buildAttachmentBlock(attachmentsForSend),
    });
    if (nextTitle && nextTitle !== currentConversation?.title) {
      setConversations((items) =>
        items.map((item) => (item.id === conversationId ? { ...item, title: nextTitle } : item))
      );
    }

    try {
      await copilotkit.runAgent({ agent });
      await conversationApi.update(conversationId, {
        title: nextTitle,
        messages: persistableMessages(agent.messages as AgentMessage[]),
      });
    } catch (error) {
      notify("error", error instanceof Error ? error.message : "智能体生成失败");
    } finally {
      await refreshWorkspaceFiles(conversationId);
    }
  }

  function composerKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
      event.preventDefault();
      void submitPrompt();
    }
  }

  if (loading) {
    return (
      <main className="loading-screen">
        <div className="brand__mark" aria-hidden="true">
          <span />
          <span />
          <span />
        </div>
        <LoaderCircle className="spin" size={18} />
        <span>正在连接文枢</span>
      </main>
    );
  }

  const servicesReady = health?.status === "ok";

  return (
    <main className={`workspace${sidebarOpen ? " workspace--sidebar" : ""}`}>
      <aside className="library">
        <div className="brand">
          <div className="brand__mark" aria-hidden="true">
            <span />
            <span />
            <span />
          </div>
          <div>
            <div className="brand__name">文枢</div>
            <div className="brand__caption">WENSHU OFFICE</div>
          </div>
          <button className="mobile-close" onClick={() => setSidebarOpen(false)} aria-label="关闭侧栏">
            <X size={16} />
          </button>
        </div>

        <button
          className="library__new"
          type="button"
          onClick={() => void createConversation()}
          disabled={agent.isRunning}
        >
          <MessageSquarePlus size={15} /> 新建对话
        </button>

        <div className="skill-strip" aria-label="已安装的办公技能">
          {[
            ["W", "DOCX"],
            ["P", "PPTX"],
            ["A", "PDF"],
            ["X", "XLSX"],
          ].map(([mark, label]) => (
            <span key={label} title={`${label} Skill 已启用`}>
              <b>{mark}</b>{label}
            </span>
          ))}
        </div>

        <div className="library__label library__label--split">
          <span>
            <MessageSquareText size={12} /> 对话
          </span>
          <button type="button" onClick={() => void createConversation()} aria-label="新建对话">
            <MessageSquarePlus size={14} />
          </button>
        </div>
        <nav className="chat-list" aria-label="对话列表">
          {conversations.length === 0 ? (
            <p className="chat-list__empty">还没有对话</p>
          ) : (
            conversations.map((conversation) => (
              <div
                className={`chat-item${
                  conversation.id === currentConversationId ? " chat-item--active" : ""
                }`}
                key={conversation.id}
              >
                <button
                  className="chat-item__main"
                  type="button"
                  onClick={() => {
                    if (!agent.isRunning) {
                      setCurrentConversationId(conversation.id);
                      setSidebarOpen(false);
                    }
                  }}
                  disabled={agent.isRunning}
                >
                  <span>{conversation.title}</span>
                </button>
                <div className="chat-item__actions">
                  <button type="button" onClick={() => void renameConversation(conversation)} aria-label="重命名对话">
                    <Pencil size={11} />
                  </button>
                  <button type="button" onClick={() => void deleteConversation(conversation)} aria-label="删除对话">
                    <Trash2 size={11} />
                  </button>
                </div>
              </div>
            ))
          )}
        </nav>

        <div className="library__footer">
          <Link href="/settings">
            <Settings2 size={14} /> 模型配置
          </Link>
          <div className={`health-row${servicesReady ? " health-row--ready" : ""}`}>
            <span className="health-dot" />
            <div>
              <strong>{servicesReady ? "服务就绪" : "检查服务配置"}</strong>
              <small>{config?.model ?? "未配置"}</small>
            </div>
          </div>
        </div>
      </aside>

      <section className="chat-shell" aria-label="与文枢对话">
        <header className="chat-header">
          <button className="mobile-menu" onClick={() => setSidebarOpen(true)} aria-label="打开侧栏">
            <Menu size={16} />
          </button>
          <div className="chat-header__title">
            <p className="eyebrow">WENSHU OFFICE</p>
            <h1>{currentConversation?.title ?? "办公文档工作台"}</h1>
          </div>
          <div className="chat-header__meta">
            <span className="model-chip">
              <Sparkles size={13} /> {config?.model ?? "未配置模型"}
            </span>
          </div>
        </header>

        <div className="chat-thread" ref={threadRef}>
          {timeline.length === 0 ? (
            <div className="chat-empty">
              <div className="chat-empty__orbit">
                <Sparkles size={22} />
              </div>
              <h2>
                你好，我是文枢。
                <br />
                今天要处理什么文件？
              </h2>
              <p>
                创建、读取、编辑与验证 DOCX、PPTX、PDF、XLSX。上传现有文件，或直接描述你要的交付物。
              </p>
              <div className="chat-empty__starters">
                {STARTERS.map((starter) => (
                  <button key={starter} type="button" onClick={() => void submitPrompt(starter)}>
                    {starter}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="chat-messages">
              {timeline.map(({ message, index, content, reasoning, files }) => (
                <article
                  className={`message message--${message.role}`}
                  key={`${message.id ?? message.role}-${index}`}
                >
                  <div className="message__avatar">
                    {message.role === "user" ? "你" : <Sparkles size={14} />}
                  </div>
                  <div className="message__body">
                    <div className="message__label">{message.role === "user" ? "你" : "文枢"}</div>
                    {message.role === "assistant" && reasoning && (
                      <details className="reasoning-block" open={index === -1}>
                        <summary>
                          <BrainCircuit size={13} />
                          <span>思考过程</span>
                          <small>{reasoning.length} 字</small>
                        </summary>
                        <div className="reasoning-block__body">{reasoning}</div>
                      </details>
                    )}
                    {message.role === "assistant" ? (
                      content ? (
                        <MarkdownMessage>{content}</MarkdownMessage>
                      ) : (
                        <p className="message__pending">正在组织回答…</p>
                      )
                    ) : (
                      <div className="user-bubble">
                        {content && <p>{content}</p>}
                        {files.length > 0 && (
                          <div className="user-bubble__files">
                            {files.map((name) => (
                              <span key={name}>
                                <FileText size={11} /> {name}
                              </span>
                            ))}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                </article>
              ))}
              {agent.isRunning && !(timeline.length > 0 && timeline[timeline.length - 1].index === -1) && (
                <div className="thinking">
                  <span />
                  <span />
                  <span />
                  文枢正在处理
                </div>
              )}
            </div>
          )}
        </div>

        <div className="composer-area">
          {attachments.length > 0 && (
            <div className="attachment-bar">
              {attachments.map((file) => (
                <div
                  className="attachment-chip"
                  key={file.id}
                  title={file.truncated ? `${file.name}（预览已截断，原文件完整保留）` : file.name}
                >
                  <FileText size={12} />
                  <span>{file.name}</span>
                  <small>{formatSize(file.size)}</small>
                  <button
                    type="button"
                    onClick={() => removeAttachment(file.id)}
                    aria-label={`移除附件 ${file.name}`}
                  >
                    <X size={11} />
                  </button>
                </div>
              ))}
            </div>
          )}
          <div className="composer">
            <input
              ref={fileInputRef}
              type="file"
              multiple
              hidden
              accept=".txt,.md,.markdown,.csv,.json,.html,.htm,.pdf,.docx,.pptx,.xlsx,.xlsm,.xltx"
              onChange={(event) => void attachFiles(event.target.files)}
            />
            <button
              className="composer__clip"
              type="button"
              onClick={() => fileInputRef.current?.click()}
              disabled={parsingFiles || agent.isRunning}
              aria-label="上传文件"
              title="上传 DOCX / PPTX / PDF / XLSX"
            >
              {parsingFiles ? <LoaderCircle className="spin" size={16} /> : <Paperclip size={16} />}
            </button>
            <textarea
              value={prompt}
              onChange={(event) => setPrompt(event.target.value)}
              onKeyDown={composerKeyDown}
              placeholder="描述要创建或修改的办公文件，也可以先上传附件…"
              rows={1}
            />
            {agent.isRunning ? (
              <button
                className="send-button send-button--stop"
                type="button"
                onClick={() => agent.abortRun()}
                aria-label="停止生成"
              >
                <Square size={14} />
              </button>
            ) : (
              <button
                className="send-button"
                type="button"
                onClick={() => void submitPrompt()}
                disabled={!prompt.trim() && attachments.length === 0}
                aria-label="发送"
              >
                <Send size={14} />
              </button>
            )}
          </div>
          <div className="composer-hint">
            <span>Ctrl / ⌘ + Enter 发送</span>
            <span>DOCX · PPTX · PDF · XLSX · 单文件 ≤ 50 MB</span>
          </div>
        </div>
      </section>

      <aside className="artifact-panel" aria-label="当前对话工作区文件">
        <header className="artifact-panel__header">
          <div>
            <span className="artifact-panel__icon"><FolderOpen size={16} /></span>
            <div>
              <p>WORKSPACE</p>
              <h2>工作区文件</h2>
            </div>
          </div>
          <button
            type="button"
            onClick={() => {
              if (currentConversationId) {
                void refreshWorkspaceFiles(currentConversationId, true);
              }
            }}
            disabled={!currentConversationId || refreshingFiles}
            aria-label="刷新工作区文件"
            title="刷新"
          >
            <RefreshCw className={refreshingFiles ? "spin" : ""} size={14} />
          </button>
        </header>
        <div className="artifact-panel__summary">
          <strong>{workspaceFiles.length}</strong>
          <span>个可下载文件</span>
        </div>
        <div className="artifact-list">
          {workspaceFiles.length === 0 ? (
            <div className="artifact-list__empty">
              <FileText size={20} />
              <p>还没有文件</p>
              <span>上传附件或让文枢生成文档后，会自动出现在这里。</span>
            </div>
          ) : (
            workspaceFiles.map((file) => (
              <a
                className="artifact-item"
                href={file.download_url}
                key={file.path}
                download={file.name}
                target="_blank"
                rel="noreferrer"
                title={`下载 ${file.name}`}
              >
                <span className={`artifact-item__kind artifact-item__kind--${file.kind}`}>
                  {file.name.split(".").pop()?.slice(0, 4).toUpperCase() ?? "FILE"}
                </span>
                <span className="artifact-item__content">
                  <strong>{file.name}</strong>
                  <small>{formatSize(file.size)} · {formatModified(file.modified_at)}</small>
                </span>
                <Download size={14} />
              </a>
            ))
          )}
        </div>
        <footer className="artifact-panel__footer">
          仅显示当前对话中的交付文件；生成脚本与内部临时文件已隐藏。
        </footer>
      </aside>

      {sidebarOpen && (
        <button
          className="scrim"
          type="button"
          aria-label="关闭面板"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      {toast && (
        <div className={`toast toast--${toast.kind}`} role="status">
          {toast.kind === "success" ? <Check size={15} /> : <X size={15} />}
          <span>{toast.message}</span>
          <button type="button" onClick={() => setToast(null)} aria-label="关闭提示">
            <X size={13} />
          </button>
        </div>
      )}
    </main>
  );
}
