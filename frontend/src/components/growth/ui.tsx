import type { ReactNode } from "react";
import { useParams } from "react-router";
import { Loader2 } from "lucide-react";
import { useProjectSummary } from "../../hooks/useProject";
import { LoadingSpinner } from "../common/LoadingSpinner";
import { ErrorAlert } from "../common/ErrorAlert";
import { ProjectHeader } from "../project/ProjectHeader";
import { ProjectTabs } from "../project/ProjectTabs";
import type { Project } from "../../types";

/** Project header + tabs, then the page body. Used by the Grow tabs. */
export function ProjectGrowthLayout({ children }: { children: (project: Project) => ReactNode }) {
  const { id } = useParams();
  const projectId = Number(id);
  const { data, isLoading, error } = useProjectSummary(projectId);
  if (isLoading) return <LoadingSpinner />;
  if (error) return <ErrorAlert message={error.message} />;
  if (!data) return <ErrorAlert message="Project not found" />;
  return (
    <div>
      <ProjectHeader project={data.project} isPaused={data.is_paused} />
      <ProjectTabs projectId={projectId} />
      <div className="space-y-6">{children(data.project)}</div>
    </div>
  );
}

export function Card({ title, actions, children, className = "" }: {
  title?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`rounded-3xl border border-slate-200/80 bg-white/90 p-6 shadow-sm ${className}`}>
      {(title || actions) && (
        <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
          {title ? <h2 className="text-lg font-semibold text-slate-900">{title}</h2> : <span />}
          {actions ? <div className="flex flex-wrap gap-2">{actions}</div> : null}
        </div>
      )}
      {children}
    </section>
  );
}

export function Button({ children, onClick, loading, disabled, variant = "primary", type = "button" }: {
  children: ReactNode;
  onClick?: () => void;
  loading?: boolean;
  disabled?: boolean;
  variant?: "primary" | "secondary" | "danger";
  type?: "button" | "submit";
}) {
  const styles = {
    primary: "bg-slate-900 text-white hover:bg-slate-800",
    secondary: "border border-slate-200 bg-white text-slate-700 hover:border-slate-300 hover:text-slate-900",
    danger: "border border-red-200 bg-white text-red-600 hover:bg-red-50",
  }[variant];
  return (
    <button
      type={type}
      onClick={onClick}
      disabled={disabled || loading}
      className={`inline-flex items-center justify-center gap-2 rounded-xl px-4 py-2 text-sm font-semibold transition-colors disabled:opacity-50 ${styles}`}
    >
      {loading ? <Loader2 size={14} className="animate-spin" /> : null}
      {children}
    </button>
  );
}

export function ErrorText({ error }: { error: unknown }) {
  if (!error) return null;
  return <p className="mt-2 text-sm text-red-600">{error instanceof Error ? error.message : String(error)}</p>;
}

export function Note({ children, tone = "slate" }: { children: ReactNode; tone?: "slate" | "amber" | "emerald" }) {
  const styles = {
    slate: "border-slate-200 bg-slate-50 text-slate-600",
    amber: "border-amber-200 bg-amber-50 text-amber-800",
    emerald: "border-emerald-200 bg-emerald-50 text-emerald-800",
  }[tone];
  return <div className={`rounded-2xl border px-4 py-3 text-sm ${styles}`}>{children}</div>;
}

export function ScoreBadge({ score }: { score?: number }) {
  if (score === undefined || score === null) return null;
  const color = score >= 70 ? "bg-emerald-100 text-emerald-800" : score >= 45 ? "bg-amber-100 text-amber-800" : "bg-red-100 text-red-700";
  return <span className={`rounded-full px-3 py-1 text-sm font-bold ${color}`}>{score}/100</span>;
}

export function BulletList({ items }: { items?: string[] }) {
  if (!items?.length) return <p className="text-sm text-slate-400">None</p>;
  return (
    <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">
      {items.map((x, i) => <li key={i}>{x}</li>)}
    </ul>
  );
}

export const inputClass =
  "w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm placeholder:text-slate-400 focus:border-brand-500 focus:outline-none";

/** "2026-12-01" -> "Dec 1, 2026" (dates are parsed as local calendar days, not UTC). */
export function fmtDate(value?: string | null): string {
  if (!value) return "";
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(value);
  const d = m ? new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3])) : new Date(value);
  return Number.isNaN(d.getTime()) ? value : d.toLocaleDateString("en", { month: "short", day: "numeric", year: "numeric" });
}

export function fmtNum(n?: number | null): string {
  if (n === undefined || n === null) return "—";
  return Intl.NumberFormat("en", { notation: n >= 10000 ? "compact" : "standard", maximumFractionDigits: 2 }).format(n);
}
