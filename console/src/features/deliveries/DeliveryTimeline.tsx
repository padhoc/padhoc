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
  done: "bg-emerald-600 text-white",
  current: "bg-amber-500 text-white animate-pulse",
  failed: "bg-red-600 text-white",
  todo: "bg-muted text-muted-foreground",
  skipped: "bg-slate-300 text-white",
};

export function DeliveryTimeline({ delivery, className }: { delivery: Delivery; className?: string }) {
  const steps = deliverySteps(delivery);
  return (
    <ol className={cn("relative space-y-4 border-l pl-6", className)}>
      {steps.map((step, i) => (
        <li key={i} className="relative">
          <span
            className={cn(
              "absolute -left-[31px] top-0.5 flex h-5 w-5 items-center justify-center rounded-full ring-4 ring-card",
              RING[step.state],
            )}
            aria-hidden
          >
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
          {step.note ? <p className="mt-1 text-sm text-foreground/80">“{step.note}”</p> : null}
        </li>
      ))}
    </ol>
  );
}
