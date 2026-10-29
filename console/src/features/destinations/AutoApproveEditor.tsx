import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import type { AutoApproveRule, Purpose } from "@/lib/types";
import { Plus, Trash2 } from "lucide-react";

/** One rule as form strings. Empty optional fields mean "no such condition". */
export interface AutoApproveRow {
  id?: string;
  version?: number;
  enabled: boolean;
  purpose: string;
  max_rows: string;
  min_rows: string;
  columns: string;
  max_change: string;
  max_per_day: string;
}

const blank = (purpose: string): AutoApproveRow => ({
  enabled: true,
  purpose,
  max_rows: "",
  min_rows: "",
  columns: "",
  max_change: "",
  max_per_day: "",
});

export function rulesToRows(rules: AutoApproveRule[]): AutoApproveRow[] {
  return rules.map((r) => ({
    id: r.id ?? undefined,
    version: r.version ?? undefined,
    enabled: r.enabled ?? true,
    purpose: r.purpose,
    max_rows: String(r.max_rows),
    min_rows: r.min_rows ? String(r.min_rows) : "",
    columns: (r.columns ?? []).join(", "),
    max_change: r.max_change != null ? String(Math.round(r.max_change * 1000) / 10) : "",
    max_per_day: r.max_per_day ? String(r.max_per_day) : "",
  }));
}

const positive = (text: string): number | null => {
  const value = Number(text);
  return text.trim() && Number.isFinite(value) && value > 0 ? Math.trunc(value) : null;
};

export function rowsToRules(rows: AutoApproveRow[]): AutoApproveRule[] {
  return rows
    .filter((r) => r.purpose.trim() && positive(r.max_rows) !== null)
    .map((r) => {
      const change = Number(r.max_change);
      const columns = r.columns
        .split(",")
        .map((c) => c.trim())
        .filter(Boolean);
      return {
        ...(r.id ? { id: r.id, version: r.version } : {}),
        enabled: r.enabled,
        purpose: r.purpose.trim(),
        max_rows: positive(r.max_rows) ?? 1,
        min_rows: positive(r.min_rows),
        columns: columns.length ? columns : null,
        max_change:
          r.max_change.trim() && Number.isFinite(change) ? Math.min(Math.max(change, 0), 100) / 100 : null,
        max_per_day: positive(r.max_per_day),
      };
    });
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="space-y-1">
      <span className="block text-xs text-muted-foreground">{label}</span>
      {children}
    </label>
  );
}

/** Rules that approve one sealed file without a person (ADR 0010). Every condition must hold. */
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
    <div className="space-y-3">
      {rows.length === 0 ? (
        <p className="text-xs text-muted-foreground">
          No rules: every delivery to this destination needs a human decision.
        </p>
      ) : (
        <p className="text-xs text-muted-foreground">
          A rule approves a file when every condition holds. Below the workspace's k-threshold a person always
          decides, and with a maximum change the first delivery of a list goes to a person.
        </p>
      )}
      {rows.map((row, i) => (
        <div key={row.id ?? i} className="space-y-3 rounded-lg border p-3">
          <div className="flex items-center gap-2">
            <Switch
              checked={row.enabled}
              onCheckedChange={(enabled) => update(i, { enabled })}
              disabled={disabled}
              aria-label="Rule enabled"
            />
            <span className="text-xs text-muted-foreground">
              {row.enabled ? "On" : "Off"}
              {row.id ? ` · rule ${row.id} v${row.version ?? 1}` : " · new rule"}
            </span>
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              className="ml-auto"
              aria-label="Remove rule"
              onClick={() => onChange(rows.filter((_, idx) => idx !== i))}
              disabled={disabled}
            >
              <Trash2 />
            </Button>
          </div>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            <Field label="Purpose">
              <Select
                value={row.purpose}
                onValueChange={(v) => update(i, { purpose: v })}
                disabled={disabled}
              >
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
            </Field>
            <Field label="At most rows">
              <Input
                type="number"
                min={1}
                value={row.max_rows}
                onChange={(e) => update(i, { max_rows: e.target.value })}
                disabled={disabled}
              />
            </Field>
            <Field label="At least rows">
              <Input
                type="number"
                min={1}
                value={row.min_rows}
                onChange={(e) => update(i, { min_rows: e.target.value })}
                disabled={disabled}
                placeholder="k-threshold"
              />
            </Field>
            <Field label="Max change since a person approved (%)">
              <Input
                type="number"
                min={0}
                max={100}
                value={row.max_change}
                onChange={(e) => update(i, { max_change: e.target.value })}
                disabled={disabled}
                placeholder="no limit"
              />
            </Field>
            <Field label="Max rule approvals per day">
              <Input
                type="number"
                min={1}
                value={row.max_per_day}
                onChange={(e) => update(i, { max_per_day: e.target.value })}
                disabled={disabled}
                placeholder="no limit"
              />
            </Field>
            <Field label="Only these columns">
              <Input
                value={row.columns}
                onChange={(e) => update(i, { columns: e.target.value })}
                disabled={disabled}
                placeholder="any, e.g. email, tier"
              />
            </Field>
          </div>
        </div>
      ))}
      <Button
        type="button"
        variant="outline"
        size="sm"
        onClick={() => onChange([...rows, blank(purposes[0]?.slug ?? "")])}
        disabled={disabled}
      >
        <Plus /> Add rule
      </Button>
    </div>
  );
}
