import { CopyButton } from "@/components/CopyButton";
import { cn } from "@/lib/utils";

export function SqlBlock({
  sql,
  className,
  label,
}: { sql: string | null | undefined; className?: string; label?: string }) {
  if (!sql) return <span className="text-sm text-muted-foreground">–</span>;
  return (
    <div className={cn("group relative overflow-hidden rounded-xl border bg-muted/50", className)}>
      {label ? (
        <div className="border-b px-4 py-2 text-xs font-medium text-muted-foreground">{label}</div>
      ) : null}
      <div className="absolute right-1.5 top-1.5 opacity-60 transition-opacity duration-150 group-hover:opacity-100">
        <CopyButton value={sql} label="Copy SQL" />
      </div>
      <pre className="overflow-x-auto whitespace-pre-wrap break-words px-4 py-3 pr-12 font-mono text-[12.5px] leading-relaxed text-foreground/90">
        {sql}
      </pre>
    </div>
  );
}
