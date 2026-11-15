import { SectionTitle } from "@/components/PageHeader";
import { formatNumber } from "@/lib/format";
import type { Question, QuestionCell } from "@/lib/types";
import { Quote } from "lucide-react";

function display(value: QuestionCell[string] | undefined): string {
  if (value === null || value === undefined) return "–";
  if (typeof value === "number") return formatNumber(value);
  return String(value);
}

/** One `analyze` answer as a table. Every number describes at least k people (ADR 0013). */
export function QuestionCard({ question }: { question: Question }) {
  const measures = question.columns.filter((c) => question.cells.some((cell) => typeof cell[c] === "number"));
  const first = measures[0];
  const largest = first
    ? Math.max(
        ...question.cells.map((cell) => (typeof cell[first] === "number" ? (cell[first] as number) : 0)),
        1,
      )
    : 1;
  return (
    <div className="overflow-hidden rounded-xl border bg-card shadow-xs">
      <div className="border-b px-4 py-3">
        <div className="text-2xs font-medium uppercase text-muted-foreground">
          Question #{question.number}
        </div>
        <p className="mt-1 text-sm">{question.description}</p>
      </div>
      {question.cells.length ? (
        <div className="max-h-80 overflow-auto">
          <table className="data-table">
            <thead>
              <tr>
                {question.columns.map((c) => (
                  <th key={c} className="font-mono">
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {question.cells.map((cell, i) => (
                <tr key={i}>
                  {question.columns.map((c) => (
                    <td
                      key={c}
                      className={typeof cell[c] === "number" ? "text-right font-mono text-xs" : "text-xs"}
                    >
                      {c === first && typeof cell[c] === "number" ? (
                        <span className="inline-flex items-center justify-end gap-2">
                          <span className="hidden h-1.5 w-16 overflow-hidden rounded-full bg-muted sm:inline-block">
                            <span
                              className="block h-full rounded-full bg-foreground/70"
                              style={{ width: `${((cell[c] as number) / largest) * 100}%` }}
                            />
                          </span>
                          {display(cell[c])}
                        </span>
                      ) : (
                        display(cell[c])
                      )}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="px-4 py-3 text-sm text-muted-foreground">Every group was too small to show.</p>
      )}
      <div className="border-t px-4 py-2 text-xs text-muted-foreground">
        Each number describes at least {question.protection.min_people} people; counts move by up to{" "}
        {question.protection.count_noise.replace("±", "")}.
        {question.withheld_cells ? ` ${question.withheld_cells} smaller groups withheld.` : ""}
      </div>
    </div>
  );
}

/** Why the agent wants this list: its rationale and the questions it cited. */
export function Reasoning({ rationale, questions }: { rationale: string | null; questions: Question[] }) {
  if (!rationale && !questions.length) return null;
  return (
    <section>
      <SectionTitle>Why the agent wants this list</SectionTitle>
      <div className="space-y-3">
        {rationale ? (
          <blockquote className="flex gap-3 rounded-xl border bg-card p-5 text-[15px] leading-relaxed shadow-xs">
            <Quote className="mt-1 h-4 w-4 shrink-0 text-muted-foreground" aria-hidden />
            <span>{rationale}</span>
          </blockquote>
        ) : null}
        {questions.map((question) => (
          <QuestionCard key={question.id} question={question} />
        ))}
      </div>
    </section>
  );
}
