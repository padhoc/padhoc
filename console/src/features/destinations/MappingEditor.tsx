import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Plus, Trash2 } from "lucide-react";
import * as React from "react";

export interface MappingRow {
  column: string;
  attribute: string;
}

export function mappingToRows(mapping: Record<string, string>): MappingRow[] {
  return Object.entries(mapping).map(([column, attribute]) => ({ column, attribute }));
}

export function rowsToMapping(rows: MappingRow[]): Record<string, string> {
  const out: Record<string, string> = {};
  for (const row of rows) {
    const c = row.column.trim();
    const a = row.attribute.trim();
    if (c && a) out[c] = a;
  }
  return out;
}

/** Snapshot column → destination attribute pairs (Brevo attribute names, Resend first_name/last_name). */
export function MappingEditor({
  rows,
  onChange,
  attributePlaceholder = "ATTRIBUTE",
  suggestions,
  disabled,
}: {
  rows: MappingRow[];
  onChange: (rows: MappingRow[]) => void;
  attributePlaceholder?: string;
  suggestions?: string[];
  disabled?: boolean;
}) {
  const listId = React.useId();
  const update = (i: number, patch: Partial<MappingRow>) =>
    onChange(rows.map((r, idx) => (idx === i ? { ...r, ...patch } : r)));
  return (
    <div className="space-y-2">
      {rows.length === 0 ? (
        <p className="text-xs text-muted-foreground">No mapping: only the key column is sent.</p>
      ) : null}
      {rows.map((row, i) => (
        <div key={i} className="grid grid-cols-[1fr_auto_1fr_auto] items-center gap-2">
          <Input
            aria-label="Snapshot column"
            className="font-mono text-xs"
            placeholder="first_name"
            value={row.column}
            onChange={(e) => update(i, { column: e.target.value })}
            disabled={disabled}
          />
          <span className="text-muted-foreground" aria-hidden>
            →
          </span>
          <Input
            aria-label="Destination attribute"
            className="font-mono text-xs"
            placeholder={attributePlaceholder}
            value={row.attribute}
            list={suggestions ? listId : undefined}
            onChange={(e) => update(i, { attribute: e.target.value })}
            disabled={disabled}
          />
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            aria-label="Remove mapping"
            onClick={() => onChange(rows.filter((_, idx) => idx !== i))}
            disabled={disabled}
          >
            <Trash2 />
          </Button>
        </div>
      ))}
      {suggestions ? (
        <datalist id={listId}>
          {suggestions.map((s) => (
            <option key={s} value={s} />
          ))}
        </datalist>
      ) : null}
      <Button
        type="button"
        variant="outline"
        size="sm"
        onClick={() => onChange([...rows, { column: "", attribute: "" }])}
        disabled={disabled}
      >
        <Plus /> Add mapping
      </Button>
    </div>
  );
}
