import { formatNumber, formatPercent } from "@/lib/format";
import type { Distribution } from "@/lib/types";
import { cn } from "@/lib/utils";

function columnLabel(name: string): string {
  if (name === "_email_domain") return "e-mail domain";
  return name;
}

/** One column's distribution as a horizontal bar list. */
export function DistributionCard({
  name,
  distribution,
  total,
}: { name: string; distribution: Distribution; total: number }) {
  const synthetic = name.startsWith("_");
  return (
    <div className="rounded-xl border bg-card p-4 shadow-xs transition-shadow duration-200 hover:shadow-sm">
      <div className="mb-3 flex items-baseline justify-between gap-2">
        <h4 className={cn("truncate font-mono text-xs font-semibold", synthetic && "italic")} title={name}>
          {columnLabel(name)}
        </h4>
        {"high_cardinality" in distribution && distribution.high_cardinality ? (
          <span className="text-2xs text-muted-foreground">high cardinality</span>
        ) : distribution.distinct === null ? null : (
          <span className="text-2xs text-muted-foreground">
            {formatNumber(distribution.distinct)} distinct
          </span>
        )}
      </div>
      {"high_cardinality" in distribution && distribution.high_cardinality ? (
        <p className="text-xs text-muted-foreground">
          Too many distinct values to summarize
          {distribution.nulls ? `; ${formatNumber(distribution.nulls)} null` : ""}.
        </p>
      ) : (
        <ul className="space-y-1.5">
          {distribution.values.map((v, i) => {
            const pct = total ? (v.count / total) * 100 : 0;
            return (
              <li
                key={i}
                className="grid grid-cols-[minmax(0,6rem)_minmax(3rem,1fr)_auto] items-center gap-2 text-xs"
              >
                <span className="truncate font-mono" title={v.value ?? "null"}>
                  {v.value === null || v.value === "" ? (
                    <em className="text-muted-foreground">null</em>
                  ) : (
                    v.value
                  )}
                </span>
                <span className="h-2 overflow-hidden rounded-full bg-muted" aria-hidden>
                  <span
                    className="block h-full origin-left animate-bar-grow rounded-full bg-foreground/80"
                    style={{ width: `${Math.max(pct, 0.5)}%`, animationDelay: `${Math.min(i, 10) * 40}ms` }}
                  />
                </span>
                <span className="whitespace-nowrap tabular-nums text-muted-foreground">
                  {formatNumber(v.count)}{" "}
                  <span className="text-[10px]">({formatPercent(v.count, total)})</span>
                </span>
              </li>
            );
          })}
          {distribution.other ? (
            <li className="grid grid-cols-[minmax(0,6rem)_minmax(3rem,1fr)_auto] items-center gap-2 text-xs text-muted-foreground">
              <span className="italic">other</span>
              <span className="h-2 overflow-hidden rounded-full bg-muted" aria-hidden>
                <span
                  className="block h-full origin-left animate-bar-grow rounded-full bg-foreground/25"
                  style={{ width: `${total ? (distribution.other / total) * 100 : 0}%` }}
                />
              </span>
              <span className="tabular-nums">{formatNumber(distribution.other)}</span>
            </li>
          ) : null}
          {distribution.nulls ? (
            <li className="grid grid-cols-[minmax(0,6rem)_minmax(3rem,1fr)_auto] items-center gap-2 text-xs text-muted-foreground">
              <span className="italic">null</span>
              <span className="h-2 overflow-hidden rounded-full bg-muted" aria-hidden>
                <span
                  className="block h-full origin-left animate-bar-grow rounded-full bg-foreground/25"
                  style={{ width: `${total ? (distribution.nulls / total) * 100 : 0}%` }}
                />
              </span>
              <span className="tabular-nums">{formatNumber(distribution.nulls)}</span>
            </li>
          ) : null}
        </ul>
      )}
    </div>
  );
}

export function Distributions({
  distributions,
  total,
}: { distributions: Record<string, Distribution>; total: number }) {
  const entries = Object.entries(distributions);
  if (!entries.length)
    return <p className="text-sm text-muted-foreground">No distributions in this report.</p>;
  // Real columns first, synthetic ones (e.g. _email_domain) last.
  entries.sort(([a], [b]) => Number(a.startsWith("_")) - Number(b.startsWith("_")) || a.localeCompare(b));
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      {entries.map(([name, dist]) => (
        <DistributionCard key={name} name={name} distribution={dist} total={total} />
      ))}
    </div>
  );
}
