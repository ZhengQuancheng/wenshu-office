# 文枢 · 办公文档智能体

文枢是一个可直接运行的办公文档工作台：Agno 负责 Agent、会话和 Skills 编排，AG-UI
负责流式事件协议，CopilotKit v2 负责连接 Next.js 前端与 Python 后端。项目内置 DOCX、PPTX、PDF、
XLSX 四个文档 Skill，可以读取、创建、编辑、验证并交付实际文件。

## 已实现

- Agno 原生 `Skills(loaders=[LocalSkills(...)])` 接入四个办公 Skill
- 独立对话与持久化历史；每个对话拥有隔离文件工作区
- 上传 DOCX、PPTX、PDF、XLSX/XLSM 与常见文本/数据文件（单文件默认不超过 50 MB）
- 右侧工作区文件栏实时展示当前对话上传和生成的可交付文件，并提供直接下载
- Agent 可预览办公文件、编写 Python/Node.js 生成脚本、运行 Skill 自带脚本并发布下载链接
- CopilotKit v2 + AG-UI 流式回答、工具调用和推理内容展示
- OpenAI Chat Completions 兼容模型的网页配置、热更新与连接测试
- 删除对话时同步清理对应的 Agno 会话和本地工作区

## 架构

```text
浏览器（Next.js 办公工作台）
  ├─ /backend/* ─────────► FastAPI：对话、配置、文件上传与下载
  └─ /api/copilotkit ────► CopilotRuntime v2 ─► HttpAgent ─► /agui
                                                              │
                               Agno Agent ◄────────────────────┘
                                 ├─ LocalSkills：docx / pptx / pdf / xlsx
                                 ├─ OfficeWorkspaceTools
                                 └─ OpenAI-compatible 主模型
```

工作区数据位于：

```text
data/
├─ chat.db
├─ runtime-config.json
├─ conversations/<conversation-id>.json
└─ workspaces/<conversation-id>/
   ├─ 用户上传的原文件
   ├─ Agent 生成脚本
   └─ 可下载的交付文件
```

## 环境要求

- Python 3.12
- Node.js 20+
- `uv`
- LibreOffice Writer、Calc、Impress（公式重算、Office 转 PDF、渲染验证；Debian/Ubuntu 通常安装
  `libreoffice-writer libreoffice-calc libreoffice-impress`）
- Pandoc（DOCX/PPTX 文本读取的 Skill 工作流）
- Poppler 工具（建议安装 `pdftoppm` / `pdftotext`）
- qpdf（高级 PDF 操作）

## 安装

```bash
cd backend
uv sync
npm install

cd ../frontend
npm install
```

模型配置可使用环境变量，也可启动后在设置页保存：

```bash
cd backend
cp .env.example .env
```

```dotenv
MAIN_MODEL_BASE_URL=https://api.deepseek.com
MAIN_MODEL_ID=deepseek-v4-flash
MAIN_MODEL_API_KEY=...
```

## 启动

分别打开两个终端：

```bash
# 终端 1：Agno + FastAPI + AG-UI
cd backend
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# 终端 2：Next.js + CopilotKit
cd frontend
npm run dev
```

访问 <http://localhost:3000>，后端 OpenAPI 位于 <http://127.0.0.1:8000/docs>。

## 使用方式

1. 上传待处理的办公文件，或直接描述要创建的交付物。
2. Agent 会按文件类型加载对应 Skill，检查当前对话工作区并执行生成/编辑脚本。
3. 生成成功后，右侧工作区会自动刷新可交付文件；点击文件即可下载，回答中也会提供下载链接。
4. 一个对话内可以继续迭代同一批文件；切换对话后工作区互相不可见。

## 验证

```bash
cd backend
uv run ruff check app tests
uv run pytest

cd ../frontend
npm run lint
npm run build
```

## Skill 来源与许可

`backend/skills/{docx,pptx,pdf,xlsx}` 原样取自
[`anthropics/skills`](https://github.com/anthropics/skills) 的提交
`3b3fad96af16a10759d930941b4520ba0c40edae`。四个目录均保留原始 `LICENSE.txt`。

这些文档 Skill 是 **source-available，不是开源软件**。Anthropic 的许可证包含复制、保留、衍生和分发限制；
使用、提交或部署本项目之前，请先确认你的 Anthropic 协议允许对应行为。详见
[THIRD_PARTY_SKILLS.md](./THIRD_PARTY_SKILLS.md) 与各 Skill 的 `LICENSE.txt`。

## 安全说明

Agent 能执行自己生成的 Python/Node.js 文件，这对复杂办公文档制作是必要能力，但也意味着它不应直接作为
不受信任的多租户服务部署。生产环境应把后端放入无凭据、无外网、限制 CPU/内存/运行时长的容器或沙箱，
并为每个租户提供独立存储。当前实现已限制工具路径到对话工作区、禁用 shell 管道并设置超时，但这不能替代
操作系统级隔离。

依赖审计提示 `pptxgenjs@4.0.1` 间接使用的最新版 `image-size@2.0.2` 存在针对 ICNS/JXL/HEIF
恶意图片的拒绝服务公告，且截至本项目锁定时上游尚无修复版本。不要让 Agent 处理来源不可信的这些图片格式；
生产部署仍应设置文件类型、大小、内存和执行时间限制。

最新版 `@copilotkit/runtime@1.69.0` 还携带一个本项目未启用的 Google Vertex provider 链路；其中锁定的
`@ai-sdk/google-vertex@3.0.165` 已是该主版本最新发布，但其旧版 `provider-utils/undici` 仍会被
`npm audit` 标为高风险。文枢的 CopilotRuntime 只注册 `HttpAgent`，不会配置该 provider；在上游发布
兼容补丁前，生产环境仍应限制前端运行时出网并定期重新审计。
