import { CopyButton } from "@/components/CopyButton";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { shortFingerprint } from "@/lib/format";
import { cn } from "@/lib/utils";

export function Fingerprint({
  value,
  full = false,
  className,
}: {
  value: string | null | undefined;
  full?: boolean;
  className?: string;
}) {
  if (!value) return <span className="text-muted-foreground">–</span>;
  if (full) {
    return (
      <span className={cn("inline-flex max-w-full items-center gap-1", className)}>
        <code className="break-all rounded bg-muted px-1.5 py-0.5 font-mono text-xs">{value}</code>
        <CopyButton value={value} label="Copy fingerprint" />
      </span>
    );
  }
  return (
    <span className={cn("inline-flex items-center gap-0.5", className)}>
      <Tooltip>
        <TooltipTrigger asChild>
          <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-xs">{shortFingerprint(value)}</code>
        </TooltipTrigger>
        <TooltipContent className="max-w-md break-all font-mono">{value}</TooltipContent>
      </Tooltip>
      <CopyButton value={value} label="Copy fingerprint" />
    </span>
  );
}

export function Mono({ children, className }: { children: React.ReactNode; className?: string }) {
  return (
    <code className={cn("rounded bg-muted px-1.5 py-0.5 font-mono text-xs", className)}>{children}</code>
  );
}

export function IdChip({ value, chars = 8 }: { value: string | null | undefined; chars?: number }) {
  if (!value) return <span className="text-muted-foreground">–</span>;
  return (
    <span className="inline-flex items-center gap-0.5">
      <Tooltip>
        <TooltipTrigger asChild>
          <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-xs">{value.slice(0, chars)}</code>
        </TooltipTrigger>
        <TooltipContent className="font-mono">{value}</TooltipContent>
      </Tooltip>
      <CopyButton value={value} label="Copy id" />
    </span>
  );
}
