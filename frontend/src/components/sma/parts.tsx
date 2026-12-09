import type { ReactNode } from "react";
import { ArrowDownRight, ArrowUpRight, Minus } from "lucide-react";
import type { DataSource, SmaPlatform } from "../../api/sma";

export const PLATFORM_META: Record<SmaPlatform, { name: string; color: string; soft: string }> = {
  linkedin: { name: "LinkedIn", color: "#0A66C2", soft: "bg-sky-50 text-sky-700 ring-sky-200" },
  x: { name: "X", color: "#0f172a", soft: "bg-slate-100 text-slate-800 ring-slate-300" },
  reddit: { name: "Reddit", color: "#FF4500", soft: "bg-orange-50 text-orange-700 ring-orange-200" },
};

export const CATEGORY_ORDER = [
  "content_quality",
  "engagement",
  "consistency",
  "audience_relevance",
  "profile_optimisation",
] as const;

export type CategoryKey = (typeof CATEGORY_ORDER)[number];

export const CATEGORY_META: Record<CategoryKey, { label: string; weight: number }> = {
  content_quality: { label: "Content Quality", weight: 25 },
  engagement: { label: "Engagement", weight: 25 },
  consistency: { label: "Consistency", weight: 20 },
  audience_relevance: { label: "Audience Relevance", weight: 15 },
  profile_optimisation: { label: "Profile Optimisation", weight: 15 },
};

const SOURCE_STYLE: Record<DataSource, { label: string; cls: string; title: string }> = {
  api: { label: "API", cls: "bg-emerald-50 text-emerald-700 ring-emerald-200", title: "Official API data" },
  public: { label: "Public", cls: "bg-sky-50 text-sky-700 ring-sky-200", title: "Publicly observable information" },
  manual: { label: "Manual", cls: "bg-violet-50 text-violet-700 ring-violet-200", title: "Numbers you entered" },
  ai: { label: "AI", cls: "bg-amber-50 text-amber-700 ring-amber-200", title: "AI-generated qualitative analysis" },
  unavailable: { label: "Unavailable", cls: "bg-slate-100 text-slate-500 ring-slate-200", title: "Not available with current permissions" },
};

export function SourceBadge({ source }: { source?: DataSource | null }) {
  const s = SOURCE_STYLE[source ?? "unavailable"] ?? SOURCE_STYLE.unavailable;
  return (
    <span title={s.title} className={`inline-flex items-center rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide ring-1 ${s.cls}`}>
      {s.label}
    </span>
  );
}

export function SourceLegend() {
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
      <span className="font-medium">Data sources:</span>
      {(Object.keys(SOURCE_STYLE) as DataSource[]).map((k) => (
        <span key={k} className="inline-flex items-center gap-1"><SourceBadge source={k} /> {SOURCE_STYLE[k].title}</span>
      ))}
    </div>
  );
}

export function ProvisionalBadge({ show = true }: { show?: boolean }) {
  if (!show) return null;
  return (
    <span title="Based on limited data; will firm up as more data is available"
      className="inline-flex items-center rounded-full bg-amber-50 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-amber-700 ring-1 ring-amber-200">
      Provisional
    </span>
  );
}

export function scoreColor(score: number | null | undefined): string {
  if (score == null) return "#94a3b8";
  if (score >= 70) return "#059669";
  if (score >= 45) return "#d97706";
  return "#dc2626";
}

export function ScoreRing({ score, size = 132, provisional }: { score: number | null; size?: number; provisional?: boolean }) {
  const stroke = 11;
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const pct = score == null ? 0 : Math.max(0, Math.min(100, score)) / 100;
  const color = scoreColor(score);
  return (
    <div className="relative shrink-0" style={{ width: size, height: size }} role="img"
      aria-label={score == null ? "Score not available" : `Score ${score} out of 100${provisional ? ", provisional" : ""}`}>
      <svg width={size} height={size} className="-rotate-90">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="#e2e8f0" strokeWidth={stroke} />
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={color} strokeWidth={stroke} strokeLinecap="round"
          strokeDasharray={c} strokeDashoffset={c * (1 - pct)} style={{ transition: "stroke-dashoffset 600ms ease" }} />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <span className="text-3xl font-bold tracking-tight text-slate-900">{score ?? "—"}</span>
        <span className="text-[11px] font-medium text-slate-400">/ 100</span>
      </div>
    </div>
  );
}

export function ScoreBar({ score }: { score: number | null }) {
  return (
    <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
      <div className="h-full rounded-full transition-all duration-500"
        style={{ width: `${score ?? 0}%`, backgroundColor: scoreColor(score) }} />
    </div>
  );
}

export function DeltaBadge({ value, suffix = "" }: { value: number | null | undefined; suffix?: string }) {
  if (value == null) return null;
  const rounded = Math.round(value * 100) / 100;
  const Icon = rounded > 0 ? ArrowUpRight : rounded < 0 ? ArrowDownRight : Minus;
  const cls = rounded > 0 ? "text-emerald-700 bg-emerald-50" : rounded < 0 ? "text-red-700 bg-red-50" : "text-slate-500 bg-slate-100";
  return (
    <span className={`inline-flex items-center gap-0.5 rounded-full px-1.5 py-0.5 text-[11px] font-semibold ${cls}`}
      title="Change since the previous audit">
      <Icon size={12} />{rounded > 0 ? "+" : ""}{fmt(rounded)}{suffix}
    </span>
  );
}

export function fmt(n: number | null | undefined, digits = 2): string {
  if (n == null || Number.isNaN(n)) return "—";
  return Intl.NumberFormat("en", { notation: Math.abs(n) >= 100000 ? "compact" : "standard", maximumFractionDigits: digits }).format(n);
}

export function fmtDateTime(value?: string | null): string {
  if (!value) return "—";
  const d = new Date(value.includes("T") || value.endsWith("Z") ? value : `${value.replace(" ", "T")}Z`);
  return Number.isNaN(d.getTime()) ? value : d.toLocaleString("en", { month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit" });
}

export function fmtDay(value?: string | null): string {
  if (!value) return "—";
  const d = new Date(value.length <= 10 ? `${value}T00:00:00` : value);
  return Number.isNaN(d.getTime()) ? value : d.toLocaleDateString("en", { month: "short", day: "numeric" });
}

export function StatTile({ label, value, source, hint, delta }: {
  label: string; value: ReactNode; source?: DataSource | null; hint?: string; delta?: ReactNode;
}) {
  return (
    <div className="min-w-0 rounded-2xl border border-slate-200/70 bg-slate-50/60 px-4 py-3">
      <p className="line-clamp-2 text-[11px] font-semibold uppercase leading-tight tracking-wide text-slate-400" title={label}>{label}</p>
      <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1">
        <p className="truncate text-xl font-bold text-slate-900">{value}</p>
        {delta}
        {source ? <span className="ml-auto"><SourceBadge source={source} /></span> : null}
      </div>
      {hint ? <p className="mt-0.5 truncate text-xs text-slate-400" title={hint}>{hint}</p> : null}
    </div>
  );
}

export function SectionTitle({ children, right }: { children: ReactNode; right?: ReactNode }) {
  return (
    <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
      <h2 className="text-lg font-semibold text-slate-900">{children}</h2>
      {right}
    </div>
  );
}
