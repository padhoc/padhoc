import { cn } from "@/lib/utils";
import { ChevronRight } from "lucide-react";
import type * as React from "react";
import { Link } from "react-router-dom";

export interface Crumb {
  label: React.ReactNode;
  to?: string;
}

export function Breadcrumbs({ items }: { items: Crumb[] }) {
  if (!items.length) return null;
  return (
    <nav
      aria-label="Breadcrumb"
      className="mb-3 flex flex-wrap items-center gap-1 text-[13px] text-muted-foreground"
    >
      {items.map((item, i) => (
        <span key={i} className="inline-flex items-center gap-1">
          {i > 0 ? <ChevronRight className="h-3.5 w-3.5 text-subtle-foreground" aria-hidden /> : null}
          {item.to ? (
            <Link
              to={item.to}
              className="rounded-md px-1 py-0.5 transition-colors duration-150 hover:bg-accent hover:text-foreground"
            >
              {item.label}
            </Link>
          ) : (
            <span className="px-1 text-foreground">{item.label}</span>
          )}
        </span>
      ))}
    </nav>
  );
}

export function PageHeader({
  title,
  description,
  crumbs,
  actions,
  className,
  children,
}: {
  title: React.ReactNode;
  description?: React.ReactNode;
  crumbs?: Crumb[];
  actions?: React.ReactNode;
  className?: string;
  children?: React.ReactNode;
}) {
  return (
    <header className={cn("mb-8", className)}>
      {crumbs ? <Breadcrumbs items={crumbs} /> : null}
      <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-4">
        <div className="min-w-0">
          <h1 className="text-[26px] font-semibold leading-tight tracking-[-0.022em]">{title}</h1>
          {description ? (
            <p className="mt-1.5 max-w-2xl text-[15px] leading-relaxed text-muted-foreground">
              {description}
            </p>
          ) : null}
        </div>
        {actions ? <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div> : null}
      </div>
      {children}
    </header>
  );
}

export function SectionTitle({
  children,
  className,
  actions,
}: { children: React.ReactNode; className?: string; actions?: React.ReactNode }) {
  return (
    <div className={cn("mb-3 flex min-h-8 items-center justify-between gap-2", className)}>
      <h2 className="text-sm font-semibold tracking-[-0.01em] text-foreground">{children}</h2>
      {actions}
    </div>
  );
}
