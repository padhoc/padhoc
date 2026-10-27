import { Fingerprint, IdChip, Mono } from "@/components/Fingerprint";
import { KeyValue } from "@/components/KeyValue";
import { SectionTitle } from "@/components/PageHeader";
import { DateTime } from "@/components/RelativeTime";
import { SqlBlock } from "@/components/SqlBlock";
import { Badge } from "@/components/ui/badge";
import { Distributions } from "@/features/snapshots/Distributions";
import { formatNumber, formatPercent } from "@/lib/format";
import type { SnapshotReport as Report, Snapshot, SnapshotSummary } from "@/lib/types";
import { AlertTriangle, EyeOff, GitCompare } from "lucide-react";
import { Link } from "react-router-dom";

/** Row counts with invalid/duplicates, as a compact stat row. */
export function RowStats({ snapshot }: { snapshot: Snapshot }) {
  const rows = snapshot.rows ?? snapshot.report?.rows;
  if (!rows) return <span className="text-sm text-muted-foreground">No row counts yet.</span>;
  const invalidReasons = Object.entries(snapshot.report?.rows.invalid_reasons ?? {});
  return (
    <div className="flex flex-wrap items-end gap-x-6 gap-y-2">
      <div>
        <div className="text-2xl font-semibold tabular-nums tracking-tight">{formatNumber(rows.count)}</div>
        <div className="text-xs text-muted-foreground">rows sealed</div>
      </div>
      <div className="text-sm">
        <div className="tabular-nums">{formatNumber(rows.source_rows)}</div>
        <div className="text-xs text-muted-foreground">from the source</div>
      </div>
      <div className="text-sm">
        <div className={rows.invalid ? "tabular-nums text-amber-800" : "tabular-nums"}>
          {formatNumber(rows.invalid)}{" "}
          <span className="text-xs text-muted-foreground">
            ({formatPercent(rows.invalid, rows.source_rows)})
          </span>
        </div>
        <div className="text-xs text-muted-foreground">
          invalid keys
          {invalidReasons.length
            ? `: ${invalidReasons.map(([k, v]) => `${k} ${formatNumber(v)}`).join(", ")}`
            : ""}
        </div>
      </div>
      <div className="text-sm">
        <div className={rows.duplicates ? "tabular-nums text-amber-800" : "tabular-nums"}>
          {formatNumber(rows.duplicates)}
        </div>
        <div className="text-xs text-muted-foreground">duplicates removed</div>
      </div>
    </div>
  );
}

export function Warnings({ warnings }: { warnings: string[] }) {
  if (!warnings.length) return null;
  return (
    <ul className="space-y-1.5" aria-label="Warnings">
      {warnings.map((w, i) => (
        <li
          key={i}
          className="flex items-start gap-2 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
          <span>{w}</span>
        </li>
      ))}
    </ul>
  );
}

export function DiffSummary({
  ws,
  diff,
  parent,
}: { ws: string; diff: Report["diff"]; parent: SnapshotSummary | null | undefined }) {
  if (!diff) return null;
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-md border bg-brand-50/50 px-3 py-2 text-sm">
      <GitCompare className="h-4 w-4 text-brand-600" aria-hidden />
      <span>
        <strong className="tabular-nums">{formatNumber(diff.added)}</strong> added,{" "}
        <strong className="tabular-nums">{formatNumber(diff.removed)}</strong> removed,{" "}
        <span className="tabular-nums">{formatNumber(diff.unchanged)}</span> unchanged since{" "}
        <Link
          to={`/w/${ws}/snapshots/${diff.parent_id}`}
          className="font-medium text-brand-600 hover:underline"
        >
          snapshot {parent ? `#${parent.number}` : diff.parent_id.slice(0, 8)}
        </Link>
      </span>
    </div>
  );
}

export function ExamplesTable({ report }: { report: Report }) {
  if (!report.examples.length)
    return <p className="text-sm text-muted-foreground">No examples in this report.</p>;
  const columns = report.columns.length ? report.columns : Object.keys(report.examples[0] ?? {});
  return (
    <div className="overflow-x-auto rounded-md border bg-card">
      <table className="data-table">
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c} className="font-mono normal-case tracking-normal">
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {report.examples.map((row, i) => (
            <tr key={i}>
              {columns.map((c) => (
                <td key={c} className="font-mono text-xs">
                  {row[c] === null || row[c] === undefined ? (
                    <em className="text-muted-foreground">null</em>
                  ) : (
                    String(row[c])
                  )}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <div className="border-t px-3 py-1.5 text-[11px] text-muted-foreground">
        Values are masked; the console never shows raw rows.
      </div>
    </div>
  );
}

/** Everything an approver needs to know about a snapshot, shared by the approval and snapshot pages. */
export function SnapshotReportView({
  ws,
  snapshot,
  parent,
}: { ws: string; snapshot: Snapshot; parent?: SnapshotSummary | null }) {
  const report = snapshot.report;
  const warnings = report?.warnings?.length ? report.warnings : snapshot.warnings;
  const total = snapshot.rows?.count ?? report?.rows.count ?? 0;

  return (
    <div className="space-y-6">
      <section className="rounded-lg border bg-card p-5">
        <RowStats snapshot={snapshot} />
        {report?.diff ? (
          <div className="mt-4">
            <DiffSummary ws={ws} diff={report.diff} parent={parent} />
          </div>
        ) : null}
        {warnings.length ? (
          <div className="mt-4">
            <Warnings warnings={warnings} />
          </div>
        ) : null}
      </section>

      <section className="rounded-lg border bg-card p-5">
        <KeyValue
          columns={3}
          items={[
            { label: "Fingerprint", value: <Fingerprint value={snapshot.fingerprint} full />, wide: true },
            { label: "Purpose", value: <Badge variant="brand">{snapshot.purpose}</Badge> },
            {
              label: "Source",
              value: snapshot.source ? (
                <Link
                  to={`/w/${ws}/sources/${snapshot.source.id}`}
                  className="text-brand-600 hover:underline"
                >
                  {snapshot.source.name}
                </Link>
              ) : (
                "–"
              ),
            },
            {
              label: "Key",
              value: (
                <span>
                  <Mono>{snapshot.key.column}</Mono>{" "}
                  <span className="text-muted-foreground">({snapshot.key.type})</span>
                </span>
              ),
            },
            { label: "Catalog version id", value: <IdChip value={snapshot.catalog_version_id} /> },
            { label: "As of", value: <DateTime value={snapshot.asof} /> },
            {
              label: "Columns",
              value: snapshot.columns.length
                ? snapshot.columns.map((c) => (
                    <Mono key={c} className="mr-1">
                      {c}
                    </Mono>
                  ))
                : "–",
            },
          ]}
        />
      </section>

      <section>
        <SectionTitle>Query</SectionTitle>
        <div className="space-y-3">
          <SqlBlock sql={snapshot.query} label="As written by the agent" />
          {snapshot.resolved_query && snapshot.resolved_query !== snapshot.query ? (
            <SqlBlock sql={snapshot.resolved_query} label="As executed (segments and :asof resolved)" />
          ) : null}
        </div>
      </section>

      {report ? (
        <>
          <section>
            <SectionTitle>
              Distributions
              {report.based_on_sample ? (
                <span className="ml-2 font-normal normal-case text-muted-foreground">
                  (based on a sample)
                </span>
              ) : null}
            </SectionTitle>
            {report.suppressed ? (
              <div className="flex items-start gap-2 rounded-md border bg-muted/40 p-3 text-sm text-muted-foreground">
                <EyeOff className="mt-0.5 h-4 w-4" aria-hidden />
                <span>
                  Distributions suppressed
                  {report.suppressed_reason ? `: ${report.suppressed_reason}` : " to protect small groups."}
                </span>
              </div>
            ) : (
              <Distributions distributions={report.distributions} total={total} />
            )}
          </section>
          <section>
            <SectionTitle>Examples</SectionTitle>
            <ExamplesTable report={report} />
          </section>
        </>
      ) : (
        <p className="text-sm text-muted-foreground">
          No report yet{snapshot.status === "failed" ? " (the snapshot failed)" : ""}.
        </p>
      )}
    </div>
  );
}
