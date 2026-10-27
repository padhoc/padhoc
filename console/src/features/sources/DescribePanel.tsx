import { JsonDisclosure } from "@/components/JsonView";
import { QueryState } from "@/components/QueryState";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { CatalogView } from "@/features/templates/CatalogView";
import { useWorkspaceId } from "@/lib/auth";
import { formatNumber } from "@/lib/format";
import { useSourceDescription } from "@/lib/queries-data";
import { Bot } from "lucide-react";

/** "What the agent sees": the describe_source output, rendered like the catalog. */
export function DescribePanel({ sourceId }: { sourceId: string }) {
  const ws = useWorkspaceId();
  const describe = useSourceDescription(ws, sourceId);
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Bot className="h-4 w-4 text-foreground" aria-hidden /> What the agent sees
        </CardTitle>
        <CardDescription>
          The exact description an agent receives from describe_source: datasets, columns, segments and
          examples. Never rows.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <QueryState query={describe} rows={3}>
          {(d) => (
            <>
              <div className="rounded-md border bg-muted/40 p-3 text-sm">
                <p className="text-foreground/90">{d.how_to_query}</p>
                <p className="mt-2 text-xs text-muted-foreground">
                  Key <code className="font-mono">{d.key.column}</code> ({d.key.type}
                  {d.key.default_country ? `, ${d.key.default_country}` : ""}) · max{" "}
                  {formatNumber(d.limits.max_rows)} rows · default TTL {d.limits.default_ttl_days} days ·
                  catalog version {d.catalog_version ?? "none"}
                </p>
              </div>
              {d.catalog ? (
                <CatalogView catalog={d.catalog} compact />
              ) : (
                <p className="rounded-lg border border-dashed border-foreground/30 px-3 py-2.5 text-sm">
                  The template has no published catalog yet, so agents cannot query this source.
                </p>
              )}
              <JsonDisclosure value={d} label="Raw describe_source response" />
            </>
          )}
        </QueryState>
      </CardContent>
    </Card>
  );
}
