import { HttpAgent } from "@ag-ui/client";
import { CopilotRuntime } from "@copilotkit/runtime/v2";

export const COPILOTKIT_BASE_PATH = "/api/copilotkit";

const backendUrl = (process.env.BACKEND_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");

export const copilotRuntime = new CopilotRuntime({
  agents: {
    wenshu_agent: new HttpAgent({ url: `${backendUrl}/agui` }),
  },
});
