import { DateTime } from "@/components/RelativeTime";
import type { Delivery } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Check, Circle, Clock, X } from "lucide-react";

type StepState = "done" | "current" | "failed" | "todo" | "skipped";

interface Step {
  label: string;
  state: StepState;
  at?: string | null;
  note?: string | null;
}

/** Turn a delivery into the requested → decided → delivering → delivered/failed steps. */
export function deliverySteps(d: Delivery): Step[] {
  const approval = d.approval;
  const decided = approval?.status === "approved" || approval?.status === "rejected";
  const steps: Step[] = [{ label: "Requested", state: "done", at: d.created_at }];

  if (d.status === "rejected" || approval?.status === "rejected") {
    steps.push({ label: "Rejected", state: "failed", at: approval?.decided_at, note: approval?.comment });
    return steps;
  }
  if (d.status === "expired" || approval?.status === "expired" || approval?.status === "superseded") {
    steps.push({
      label: approval?.status === "superseded" ? "Superseded" : "Expired",
      state: "skipped",
      at: approval?.decided_at,
    });
    return steps;
  }

  steps.push({
    label: approval?.auto ? "Auto-approved" : "Approved",
    state: decided ? "done" : d.status === "pending_approval" ? "current" : "todo",
    at: approval?.decided_at,
    note: approval?.comment,
  });

  if (d.status === "failed") {
    steps.push({ label: "Delivering", state: "done" });
    steps.push({ label: "Failed", state: "failed", note: d.error });
    return steps;
  }

  const delivering = d.status === "approved" || d.status === "queued" || d.status === "delivering";
  steps.push({
    label: "Delivering",
    state: d.status === "delivered" ? "done" : delivering ? "current" : "todo",
  });
  steps.push({ label: "Delivered", state: d.status === "delivered" ? "done" : "todo", at: d.delivered_at });
  return steps;
}

const ICONS: Record<StepState, React.ReactNode> = {
  done: <Check className="h-3 w-3" />,
  current: <Clock className="h-3 w-3" />,
  failed: <X className="h-3 w-3" />,
  todo: <Circle className="h-2 w-2" />,
  skipped: <Circle className="h-2 w-2" />,
};

const RING: Record<StepState, string> = {
  done: "bg-foreground text-background",
  current: "border-[1.5px] border-foreground bg-background text-foreground",
  failed: "bg-foreground text-background",
  todo: "border bg-background text-subtle-foreground",
  skipped: "border border-dashed bg-muted text-muted-foreground",
};

export function DeliveryTimeline({ delivery, className }: { delivery: Delivery; className?: string }) {
  const steps = deliverySteps(delivery);
  return (
    <ol className={cn("relative ml-2.5 space-y-5 border-l pl-6", className)}>
      {steps.map((step, i) => (
        <li key={i} className="relative animate-fade-up" style={{ animationDelay: `${i * 70}ms` }}>
          <span
            className={cn(
              "absolute -left-[35px] top-0 flex h-5 w-5 items-center justify-center rounded-full ring-4 ring-card",
              RING[step.state],
            )}
            aria-hidden
          >
            {step.state === "current" ? (
              <span className="absolute inset-0 animate-ping-soft rounded-full border border-foreground/40" />
            ) : null}
            {ICONS[step.state]}
          </span>
          <div className={cn("text-sm font-medium", step.state === "todo" && "text-muted-foreground")}>
            {step.label}
          </div>
          {step.at ? (
            <div className="text-xs text-muted-foreground">
              <DateTime value={step.at} />
            </div>
          ) : null}
          {step.note ? <p className="mt-1.5 text-sm text-muted-foreground">“{step.note}”</p> : null}
        </li>
      ))}
    </ol>
  );
}
