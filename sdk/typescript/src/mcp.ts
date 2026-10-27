/** Helper for wiring Sealpod's MCP server into an agent host configuration. */

export interface McpServerConfig {
  mcpServers: {
    sealpod: {
      type: "http";
      url: string;
      headers: { Authorization: string };
    };
  };
}

/**
 * Return the `mcpServers` block that points an MCP host (Claude Code, Cursor, ...) at Sealpod's
 * MCP endpoint with a bearer token. A trailing slash on `baseUrl` is tolerated.
 */
export function mcpServerConfig(baseUrl: string, token: string): McpServerConfig {
  const base = baseUrl.replace(/\/+$/, "");
  return {
    mcpServers: {
      sealpod: {
        type: "http",
        url: `${base}/mcp`,
        headers: { Authorization: `Bearer ${token}` },
      },
    },
  };
}
