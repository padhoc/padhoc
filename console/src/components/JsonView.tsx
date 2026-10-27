import { CopyButton } from "@/components/CopyButton";
import { cn } from "@/lib/utils";
import { ChevronRight } from "lucide-react";
import * as React from "react";

function stringify(value: unknown): string {
  try {
    return JSON.stringify(value, null, 2) ?? "null";
  } catch {
    return String(value);
  }
}

export function JsonBlock({
  value,
  className,
  maxHeight = "24rem",
}: { value: unknown; className?: string; maxHeight?: string }) {
  const text = React.useMemo(() => stringify(value), [value]);
  return (
    <div className={cn("relative rounded-md border bg-muted/40", className)}>
      <div className="absolute right-1 top-1">
        <CopyButton value={text} label="Copy JSON" />
      </div>
      <pre className="overflow-auto p-3 pr-10 font-mono text-xs leading-relaxed" style={{ maxHeight }}>
        {text}
      </pre>
    </div>
  );
}

/** A collapsible JSON block: closed by default, with a one-line summary. */
export function JsonDisclosure({
  value,
  label = "Details",
  defaultOpen = false,
  className,
}: {
  value: unknown;
  label?: string;
  defaultOpen?: boolean;
  className?: string;
}) {
  const [open, setOpen] = React.useState(defaultOpen);
  const isEmpty =
    value === null ||
    value === undefined ||
    (typeof value === "object" && Object.keys(value as object).length === 0);
  if (isEmpty) return <span className="text-xs text-muted-foreground">–</span>;
  return (
    <div className={className}>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="inline-flex items-center gap-1 rounded text-xs font-medium text-brand-600 hover:underline focus-visible:ring-2"
        aria-expanded={open}
      >
        <ChevronRight className={cn("h-3.5 w-3.5 transition-transform", open && "rotate-90")} aria-hidden />
        {label}
      </button>
      {open ? <JsonBlock value={value} className="mt-2" /> : null}
    </div>
  );
}
