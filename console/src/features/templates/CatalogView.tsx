import { Mono } from "@/components/Fingerprint";
import { SectionTitle } from "@/components/PageHeader";
import { SqlBlock } from "@/components/SqlBlock";
import { Badge } from "@/components/ui/badge";
import type { Catalog, CatalogColumn, CatalogDataset } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Lock, ShieldAlert } from "lucide-react";

/** What an agent may do with a column in a definition (ADR 0013), as describe_source reports it. */
function rolesText(roles: NonNullable<CatalogColumn["roles"]>): string {
  const parts: string[] = [];
  if (roles.filter === true) parts.push("filter");
  else if (typeof roles.filter === "string") parts.push(`filter (${roles.filter})`);
  if (roles.group_by) parts.push("group by");
  if (roles.measures?.length) parts.push(roles.measures.join(", "));
  return parts.length ? parts.join(" · ") : "join only";
}

function DatasetCard({ dataset, compact }: { dataset: CatalogDataset; compact: boolean }) {
  const showRoles = dataset.columns.some((c) => c.roles);
  const countedBy = dataset.counts_people_by ?? dataset.person_column;
  const rowsBy = dataset.counts_rows_by ?? dataset.row_column;
  return (
    <div className="rounded-xl border bg-card">
      <div className="border-b px-4 py-3">
        <div className="flex flex-wrap items-center gap-2">
          <h4 className="font-mono text-sm font-semibold">{dataset.name}</h4>
          {(dataset.purposes ?? []).map((p) => (
            <Badge key={p} variant="outline" className="font-normal">
              {p}
            </Badge>
          ))}
        </div>
        {dataset.description ? (
          <p className="mt-1 text-sm text-muted-foreground">{dataset.description}</p>
        ) : null}
        {dataset.grain ? (
          <p className="mt-0.5 text-xs text-muted-foreground">Grain: {dataset.grain}</p>
        ) : null}
        {countedBy || rowsBy ? (
          <p className="mt-0.5 text-xs text-muted-foreground">
            {countedBy ? (
              <>
                Questions count people by <Mono>{countedBy}</Mono>
              </>
            ) : (
              "Questions count rows"
            )}
            {rowsBy ? (
              <>
                {countedBy ? "; a row without one counts on its own, by " : ", by "}
                <Mono>{rowsBy}</Mono>
              </>
            ) : null}
          </p>
        ) : null}
      </div>
      <div className="overflow-x-auto">
        <table className="data-table">
          <thead>
            <tr>
              <th>Column</th>
              <th>Type</th>
              {!compact ? <th>Description</th> : null}
              <th>Flags</th>
              {showRoles ? <th>Agents can</th> : null}
              {!compact ? <th>Allowed values</th> : null}
            </tr>
          </thead>
          <tbody>
            {dataset.columns.map((c) => (
              <tr key={c.name} className={cn(!c.exportable && "text-muted-foreground")}>
                <td className="font-mono text-xs">{c.name}</td>
                <td className="text-xs">{c.type}</td>
                {!compact ? <td className="text-xs">{c.description || "–"}</td> : null}
                <td>
                  <span className="flex flex-wrap gap-1">
                    {c.pii ? (
                      <Badge variant="attention" className="gap-1 font-normal">
                        <ShieldAlert className="h-3 w-3" /> PII
                      </Badge>
                    ) : null}
                    {!c.exportable ? (
                      <Badge variant="neutral" className="gap-1 font-normal">
                        <Lock className="h-3 w-3" /> not exportable
                      </Badge>
                    ) : null}
                    {c.nullable === false ? (
                      <Badge variant="outline" className="font-normal">
                        required
                      </Badge>
                    ) : null}
                  </span>
                </td>
                {showRoles ? (
                  <td className="whitespace-nowrap text-xs">{c.roles ? rolesText(c.roles) : "–"}</td>
                ) : null}
                {!compact ? (
                  <td className="text-xs">
                    {c.allowed_values?.length ? (
                      <span className="flex flex-wrap gap-1">
                        {c.allowed_values.map((v) => (
                          <Mono key={v}>{v}</Mono>
                        ))}
                      </span>
                    ) : (
                      "–"
                    )}
                  </td>
                ) : null}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {dataset.relations?.length ? (
        <div className="border-t px-4 py-2 text-xs text-muted-foreground">
          Relations:{" "}
          {dataset.relations.map((r, i) => (
            <span key={i}>
              {i > 0 ? "; " : ""}
              <Mono>{r.to}</Mono> on <Mono>{r.join_on}</Mono>
              {r.description ? ` (${r.description})` : ""}
            </span>
          ))}
        </div>
      ) : null}
    </div>
  );
}

/** Renders a catalog (published or draft) for humans. `compact` hides descriptions, for the describe panel. */
export function CatalogView({ catalog, compact = false }: { catalog: Catalog; compact?: boolean }) {
  return (
    <div className="space-y-6">
      {catalog.name || catalog.description ? (
        <div>
          {catalog.name ? <h3 className="text-base font-semibold">{catalog.name}</h3> : null}
          {catalog.description ? (
            <p className="text-sm text-muted-foreground">{catalog.description}</p>
          ) : null}
        </div>
      ) : null}

      <section>
        <SectionTitle>Datasets ({catalog.datasets.length})</SectionTitle>
        <div className="space-y-4">
          {catalog.datasets.map((d) => (
            <DatasetCard key={d.name} dataset={d} compact={compact} />
          ))}
        </div>
      </section>

      {catalog.segments?.length ? (
        <section>
          <SectionTitle>Segments</SectionTitle>
          <div className="overflow-x-auto rounded-xl border bg-card shadow-xs">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Slug</th>
                  <th>Name</th>
                  <th>Description</th>
                  <th>Datasets</th>
                  {!compact ? <th>SQL</th> : null}
                </tr>
              </thead>
              <tbody>
                {catalog.segments.map((s) => (
                  <tr key={s.slug}>
                    <td>
                      <Mono>{`{{segment:${s.slug}}}`}</Mono>
                    </td>
                    <td className="font-medium">{s.name}</td>
                    <td className="min-w-40 text-xs text-muted-foreground">{s.description}</td>
                    <td className="text-xs">{(s.datasets ?? []).join(", ")}</td>
                    {!compact ? <td className="min-w-64 font-mono text-xs">{s.definition ?? "–"}</td> : null}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}

      {catalog.glossary?.length ? (
        <section>
          <SectionTitle>Glossary</SectionTitle>
          <dl className="grid gap-x-6 gap-y-2 rounded-xl border bg-card p-4 sm:grid-cols-2">
            {catalog.glossary.map((g) => (
              <div key={g.term}>
                <dt className="text-sm font-medium">{g.term}</dt>
                <dd className="text-sm text-muted-foreground">{g.definition}</dd>
              </div>
            ))}
          </dl>
        </section>
      ) : null}

      {catalog.example_queries?.length ? (
        <section>
          <SectionTitle>Example queries</SectionTitle>
          <div className="grid gap-3 lg:grid-cols-2">
            {catalog.example_queries.map((q, i) => (
              <div key={i} className="rounded-xl border bg-card p-3">
                <div className="mb-1 flex items-center gap-2">
                  <span className="text-sm font-medium">{q.name}</span>
                  {q.purpose ? (
                    <Badge variant="outline" className="font-normal">
                      {q.purpose}
                    </Badge>
                  ) : null}
                </div>
                {q.description ? <p className="mb-2 text-xs text-muted-foreground">{q.description}</p> : null}
                <SqlBlock sql={q.query.trim()} />
              </div>
            ))}
          </div>
        </section>
      ) : null}
    </div>
  );
}
