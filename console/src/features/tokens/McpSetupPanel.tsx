import { CopyButton } from "@/components/CopyButton";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Bot } from "lucide-react";

/** The JSON an agent needs to connect to this server's MCP endpoint. */
export function McpSetupPanel({ token }: { token?: string }) {
  const origin = window.location.origin;
  const snippet = JSON.stringify(
    {
      mcpServers: {
        sealpod: {
          type: "http",
          url: `${origin}/mcp`,
          headers: { Authorization: `Bearer ${token ?? "<agent token>"}` },
        },
      },
    },
    null,
    2,
  );
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Bot className="h-4 w-4 text-foreground" aria-hidden /> MCP setup
        </CardTitle>
        <CardDescription>
          Give an agent this configuration with an <strong>agent</strong> token. The agent then gets
          describe_source, preview_query, create_snapshot and deliver_snapshot as tools.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <div className="relative rounded-md border bg-muted/40">
          <div className="absolute right-1 top-1">
            <CopyButton value={snippet} label="Copy JSON" />
          </div>
          <pre className="overflow-x-auto p-3 pr-10 font-mono text-xs leading-relaxed">{snippet}</pre>
        </div>
        <p className="mt-2 text-xs text-muted-foreground">
          Endpoint: <code className="font-mono">{origin}/mcp</code>. Service tokens are for consumers that
          pull approved snapshots; admin tokens for scripts that call the REST API.
        </p>
      </CardContent>
    </Card>
  );
}
