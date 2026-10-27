import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import type { Purpose } from "@/lib/types";
import { Plus, Trash2 } from "lucide-react";

export interface AutoApproveRow {
  purpose: string;
  max_rows: string;
}

export function rulesToRows(rules: { purpose: string; max_rows: number }[]): AutoApproveRow[] {
  return rules.map((r) => ({ purpose: r.purpose, max_rows: String(r.max_rows) }));
}

export function rowsToRules(rows: AutoApproveRow[]): { purpose: string; max_rows: number }[] {
  return rows
    .map((r) => ({ purpose: r.purpose.trim(), max_rows: Number(r.max_rows) }))
    .filter((r) => r.purpose && Number.isFinite(r.max_rows) && r.max_rows > 0)
    .map((r) => ({ purpose: r.purpose, max_rows: Math.trunc(r.max_rows) }));
}

/** Rules that let a delivery skip human approval: purpose + maximum row count. */
export function AutoApproveEditor({
  rows,
  onChange,
  purposes,
  disabled,
}: {
  rows: AutoApproveRow[];
  onChange: (rows: AutoApproveRow[]) => void;
  purposes: Purpose[];
  disabled?: boolean;
}) {
  const update = (i: number, patch: Partial<AutoApproveRow>) =>
    onChange(rows.map((r, idx) => (idx === i ? { ...r, ...patch } : r)));
  return (
    <div className="space-y-2">
      {rows.length === 0 ? (
        <p className="text-xs text-muted-foreground">
          No rules: every delivery to this destination needs a human decision.
        </p>
      ) : null}
      {rows.map((row, i) => (
        <div key={i} className="grid grid-cols-[1fr_auto_8rem_auto] items-center gap-2">
          <Select value={row.purpose} onValueChange={(v) => update(i, { purpose: v })} disabled={disabled}>
            <SelectTrigger aria-label="Purpose">
              <SelectValue placeholder="Purpose" />
            </SelectTrigger>
            <SelectContent>
              {purposes.map((p) => (
                <SelectItem key={p.slug} value={p.slug}>
                  {p.name} ({p.slug})
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <span className="whitespace-nowrap text-xs text-muted-foreground">up to</span>
          <Input
            aria-label="Maximum rows"
            type="number"
            min={1}
            value={row.max_rows}
            onChange={(e) => update(i, { max_rows: e.target.value })}
            disabled={disabled}
            placeholder="rows"
          />
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            aria-label="Remove rule"
            onClick={() => onChange(rows.filter((_, idx) => idx !== i))}
            disabled={disabled}
          >
            <Trash2 />
          </Button>
        </div>
      ))}
      <Button
        type="button"
        variant="outline"
        size="sm"
        onClick={() => onChange([...rows, { purpose: purposes[0]?.slug ?? "", max_rows: "" }])}
        disabled={disabled}
      >
        <Plus /> Add rule
      </Button>
    </div>
  );
}
