import { createCopilotRuntimeHandler } from "@copilotkit/runtime/v2";

import { COPILOTKIT_BASE_PATH, copilotRuntime } from "@/lib/copilot-runtime";

// Fallback for clients that use the single-route protocol when runtime discovery is interrupted.
const handler = createCopilotRuntimeHandler({
  runtime: copilotRuntime,
  basePath: COPILOTKIT_BASE_PATH,
  mode: "single-route",
});

export const GET = handler;
export const POST = handler;
export const OPTIONS = handler;
export const dynamic = "force-dynamic";
