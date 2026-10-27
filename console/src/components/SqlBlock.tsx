import { CopyButton } from "@/components/CopyButton";
import { cn } from "@/lib/utils";

export function SqlBlock({
  sql,
  className,
  label,
}: { sql: string | null | undefined; className?: string; label?: string }) {
  if (!sql) return <span className="text-sm text-muted-foreground">–</span>;
  return (
    <div className={cn("relative rounded-md border bg-brand-900 text-brand-50", className)}>
      {label ? (
        <div className="border-b border-brand-700 px-3 py-1 text-[11px] font-medium uppercase tracking-wide text-brand-200">
          {label}
        </div>
      ) : null}
      <div className="absolute right-1 top-1">
        <CopyButton
          value={sql}
          label="Copy SQL"
          className="text-brand-200 hover:bg-brand-800 hover:text-white"
        />
      </div>
      <pre className="overflow-x-auto whitespace-pre-wrap break-words p-3 pr-10 font-mono text-xs leading-relaxed">
        {sql}
      </pre>
    </div>
  );
}
