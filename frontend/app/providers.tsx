"use client";

import { CopilotKit } from "@copilotkit/react-core/v2";

export function Providers({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <CopilotKit
      runtimeUrl="/api/copilotkit"
      credentials="include"
      defaultThrottleMs={45}
      enableInspector={false}
      showDevConsole={false}
      onError={({ error, context }) => console.error("[文枢]", error, context)}
    >
      {children}
    </CopilotKit>
  );
}
