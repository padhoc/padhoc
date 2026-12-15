import { FormField, FormGrid } from "@/components/FormField";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import type { ConfigValues } from "@/features/destinations/DestinationConfigForm";
import { AGENT_PLATFORMS, AGENT_RECIPES } from "@/lib/types";

const RECIPE_LABELS: Record<(typeof AGENT_RECIPES)[number], string> = {
  plain_csv: "Plain CSV",
  sha256_csv: "CSV, keys hashed with SHA-256",
  meta_hashed_csv: "Meta's hashed CSV",
  google_hashed_csv: "Google's hashed CSV",
};

/** A platform account an agent delivers into itself, with a single-use grant per approved file (ADR 0009). */
export function AgentDestinationFields({
  values,
  onChange,
}: {
  values: ConfigValues;
  onChange: (next: ConfigValues) => void;
}) {
  const set = <K extends keyof ConfigValues>(key: K, value: ConfigValues[K]) =>
    onChange({ ...values, [key]: value });
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">
        An agent fetches each approved file itself, once, with a grant that works for minutes, and brings it
        into this account. Its credentials for the account stay with the agent; only tokens you allow to carry
        deliveries can fetch a file.
      </p>
      <FormGrid>
        <FormField id="d-platform" label="Platform" required>
          <Select value={values.platform} onValueChange={(v) => set("platform", v)}>
            <SelectTrigger id="d-platform">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {AGENT_PLATFORMS.map((p) => (
                <SelectItem key={p} value={p}>
                  {p === "other" ? "Other (a plain file)" : p}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </FormField>
        <FormField
          id="d-account"
          label="Account"
          required
          hint="Where the agent brings the file: an ad account, a list, or the agent platform itself."
        >
          <Input
            id="d-account"
            required
            className="font-mono text-xs"
            value={values.account}
            onChange={(e) => set("account", e.target.value)}
          />
        </FormField>
        <FormField id="d-recipe" label="File format">
          <Select
            value={values.recipe || "default"}
            onValueChange={(v) => set("recipe", v === "default" ? "" : v)}
          >
            <SelectTrigger id="d-recipe">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="default">The platform's own</SelectItem>
              {AGENT_RECIPES.map((r) => (
                <SelectItem key={r} value={r}>
                  {RECIPE_LABELS[r]}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </FormField>
      </FormGrid>
      <FormField id="d-notes" label="Notes" hint="Shown to approvers.">
        <Textarea id="d-notes" value={values.notes} onChange={(e) => set("notes", e.target.value)} rows={2} />
      </FormField>
    </div>
  );
}
