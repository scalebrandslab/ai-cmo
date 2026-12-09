import { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, Download, History, Loader2, RefreshCw } from "lucide-react";
import {
  exportAudit, getAudit, getSmaOverview, runAudit,
  type AuditRow, type SmaOverview, type SmaPlatform,
} from "../api/sma";
import { ProjectGrowthLayout, Button, Card, ErrorText, Note } from "../components/growth/ui";
import { LoadingSpinner } from "../components/common/LoadingSpinner";
import { useEscapeKey } from "../hooks/useEscapeKey";
import { PlatformSection } from "../components/sma/PlatformSection";
import { CompetitorsSection } from "../components/sma/CompetitorsSection";
import { RecommendationsSection } from "../components/sma/RecommendationsSection";
import { ConnectionsPanel } from "../components/sma/ConnectionsPanel";
import {
  CATEGORY_META, CATEGORY_ORDER, DeltaBadge, PLATFORM_META, ProvisionalBadge, ScoreBar, ScoreRing,
  SectionTitle, SourceBadge, SourceLegend, fmt, fmtDateTime, scoreColor,
} from "../components/sma/parts";
import type { Project } from "../types";

function ExportMenu({ auditId }: { auditId: number | null }) {
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const ref = useRef<HTMLDivElement>(null);
  useEscapeKey(() => setOpen(false), open);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);
  const run = async (format: "pdf" | "md" | "json") => {
    if (!auditId) return;
    setBusy(format); setError(null);
    try { await exportAudit(auditId, format); setOpen(false); } catch (e) { setError(e); } finally { setBusy(null); }
  };
  return (
    <div className="relative" ref={ref}>
      <Button variant="secondary" onClick={() => setOpen(!open)} disabled={!auditId}>
        <Download size={14} /> Export <ChevronDown size={14} />
      </Button>
      {open ? (
        <div className="absolute right-0 z-30 mt-2 w-52 overflow-hidden rounded-2xl border border-slate-200 bg-white py-1 shadow-xl" role="menu">
          {([["pdf", "PDF report"], ["md", "Markdown"], ["json", "Raw data (JSON)"]] as const).map(([fmtKey, label]) => (
            <button key={fmtKey} type="button" role="menuitem" onClick={() => run(fmtKey)}
              className="flex w-full items-center justify-between px-4 py-2 text-left text-sm text-slate-700 hover:bg-slate-50">
              {label} {busy === fmtKey ? <Loader2 size={14} className="animate-spin" /> : null}
            </button>
          ))}
        </div>
      ) : null}
      {error ? <div className="absolute right-0 z-30 mt-2 w-72"><ErrorText error={error} /></div> : null}
    </div>
  );
}

function ScoreOverview({ audit }: { audit: AuditRow }) {
  const r = audit.result!;
  const overall = r.scores.overall;
  const comp = r.comparison;
  return (
    <Card>
      <div className="flex flex-col gap-6">
        <div className="flex flex-col items-start gap-5 sm:flex-row sm:items-center">
          <ScoreRing score={overall.score} provisional={overall.provisional} />
          <div className="min-w-0">
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-400">Overall audit score</p>
            <div className="mt-1 flex flex-wrap items-center gap-2">
              <span className="text-2xl font-bold" style={{ color: scoreColor(overall.score) }}>
                {overall.score == null ? "Not enough data" : overall.score >= 70 ? "Strong" : overall.score >= 45 ? "Needs work" : "Weak"}
              </span>
              <ProvisionalBadge show={overall.provisional && overall.score != null} />
              {comp?.score_delta != null ? <DeltaBadge value={comp.score_delta} suffix=" pts" /> : null}
            </div>
            <p className="mt-1 max-w-2xl text-sm text-slate-500">
              {overall.score == null ? "Connect at least one account (or enter numbers manually) and re-run the audit to get a score." : overall.explanation}
            </p>
            {comp ? (
              <p className="mt-1 text-xs text-slate-400">
                Previous audit {fmtDateTime(comp.previous_date)}: {comp.previous_score == null ? "not enough data to score" : `${comp.previous_score}/100`}
              </p>
            ) : null}
          </div>
        </div>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {CATEGORY_ORDER.map((key) => {
            const c = r.scores.categories[key];
            return (
              <details key={key} className="group rounded-2xl border border-slate-200/80 bg-white p-3 open:shadow-sm">
                <summary className="cursor-pointer list-none [&::-webkit-details-marker]:hidden">
                  <div className="flex items-center justify-between gap-2">
                    <p className="truncate text-xs font-semibold text-slate-500">{CATEGORY_META[key].label}</p>
                    <span className="text-[10px] font-medium text-slate-400">{CATEGORY_META[key].weight}%</span>
                  </div>
                  <div className="mt-1 flex items-baseline gap-2">
                    <span className="text-xl font-bold text-slate-900">{c?.score ?? "—"}</span>
                    <DeltaBadge value={comp?.category_deltas?.[key]} />
                  </div>
                  <ScoreBar score={c?.score ?? null} />
                  <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                    {c?.score == null ? <span className="text-[11px] text-slate-400">Not enough data</span> : <ProvisionalBadge show={c.provisional} />}
                    {key === "audience_relevance" ? <SourceBadge source="ai" /> : null}
                    <span className="ml-auto text-[11px] font-medium text-slate-500 underline-offset-2 group-open:hidden hover:underline">Why?</span>
                  </div>
                </summary>
                <ul className="mt-2 space-y-1 border-t border-slate-100 pt-2 text-xs text-slate-600">
                  {(c?.reasons ?? []).map((x, i) => <li key={i}>{x}</li>)}
                </ul>
              </details>
            );
          })}
        </div>
      </div>
    </Card>
  );
}

function PlatformCards({ audit, selected, onSelect }: { audit: AuditRow; selected: SmaPlatform | null; onSelect: (p: SmaPlatform) => void }) {
  const r = audit.result!;
  const entries = Object.values(r.platforms).filter(Boolean);
  return (
    <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
      {entries.map((p) => {
        const s = p!.scores.overall;
        const active = selected === p!.platform;
        return (
          <button key={p!.platform} type="button" onClick={() => onSelect(p!.platform)} aria-pressed={active}
            className={`min-w-0 rounded-3xl border p-4 text-left transition ${active ? "border-slate-900 bg-white shadow-md" : "border-slate-200/80 bg-white/80 hover:border-slate-300 hover:shadow-sm"}`}>
            <div className="flex items-center justify-between gap-2">
              <p className="flex items-center gap-2 font-semibold text-slate-900">
                <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ backgroundColor: PLATFORM_META[p!.platform].color }} aria-hidden />
                {PLATFORM_META[p!.platform].name}
              </p>
              <SourceBadge source={p!.source} />
            </div>
            <p className="mt-0.5 truncate text-xs text-slate-400">{p!.handle}</p>
            <div className="mt-3 flex items-end justify-between gap-2">
              <div>
                <span className="text-3xl font-bold" style={{ color: scoreColor(s.score) }}>{s.score ?? "—"}</span>
                <span className="text-xs text-slate-400"> /100</span>
                {s.score != null && s.provisional ? <span className="ml-2 align-middle"><ProvisionalBadge /></span> : null}
              </div>
              <div className="text-right text-xs text-slate-500">
                <p>{fmt(p!.account?.followers)} followers</p>
                <p>{p!.content?.post_count ?? 0} posts · {p!.content?.avg_engagement_rate == null ? "—" : `${fmt(p!.content.avg_engagement_rate)}%`} eng.</p>
              </div>
            </div>
            {p!.errors.length ? <p className="mt-2 line-clamp-2 text-xs text-amber-700">{p!.errors[0]}</p> : null}
          </button>
        );
      })}
    </div>
  );
}

function HistoryCard({ overview, viewingId, onView }: { overview: SmaOverview; viewingId: number | null; onView: (id: number) => void }) {
  const completed = overview.history.filter((h) => h.status !== "queued" && h.status !== "running");
  if (!completed.length) return null;
  return (
    <Card>
      <SectionTitle right={<History size={16} className="text-slate-400" />}>Audit history</SectionTitle>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[480px] text-left text-sm">
          <thead className="text-[11px] uppercase tracking-wide text-slate-400"><tr><th className="py-2">Date</th><th>Period</th><th>Score</th><th>Status</th><th /></tr></thead>
          <tbody className="divide-y divide-slate-100">
            {completed.map((h) => (
              <tr key={h.id} className={viewingId === h.id ? "bg-slate-50" : ""}>
                <td className="py-2 pr-3 text-slate-700">{fmtDateTime(h.completed_at ?? h.created_at)}</td>
                <td className="pr-3 text-slate-500">{h.range_days} days</td>
                <td className="pr-3 font-semibold" style={{ color: scoreColor(h.overall_score) }}>
                  {h.overall_score ?? "—"}{h.provisional && h.overall_score != null ? <span className="ml-1 text-[10px] font-medium text-amber-600">provisional</span> : null}
                </td>
                <td className="pr-3 capitalize text-slate-500" title={h.error}>{h.status}</td>
                <td className="text-right">
                  {h.status === "completed" ? (
                    viewingId === h.id ? <span className="text-xs font-semibold text-slate-400">Viewing</span>
                      : <button type="button" onClick={() => onView(h.id)} className="text-xs font-semibold text-slate-700 hover:underline">View</button>
                  ) : null}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

function AuditBody({ project }: { project: Project }) {
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();
  const [range, setRange] = useState(30);
  const [force, setForce] = useState(false);
  const [viewingId, setViewingId] = useState<number | null>(null);
  const [platform, setPlatform] = useState<SmaPlatform | null>(null);

  const overview = useQuery({
    queryKey: ["sma", project.id],
    queryFn: () => getSmaOverview(project.id),
    refetchInterval: (q) => (q.state.data?.running ? 3000 : false),
  });
  const latest = overview.data?.latest ?? null;
  const viewingLatest = viewingId == null || viewingId === latest?.id;
  const older = useQuery({
    queryKey: ["sma-audit", viewingId],
    queryFn: () => getAudit(viewingId!),
    enabled: !viewingLatest && viewingId != null,
  });
  const audit: AuditRow | null = viewingLatest ? latest : older.data?.audit ?? null;

  const run = useMutation({
    mutationFn: () => runAudit(project.id, range, force),
    onSuccess: () => { setViewingId(null); qc.invalidateQueries({ queryKey: ["sma", project.id] }); },
  });

  const platforms = useMemo(() => Object.keys(audit?.result?.platforms ?? {}) as SmaPlatform[], [audit]);
  // Default to the first platform that actually has data, not one that is unavailable.
  const firstWithData = platforms.find((p) => audit?.result?.platforms[p]?.source !== "unavailable");
  const active = platform && platforms.includes(platform) ? platform : firstWithData ?? platforms[0] ?? null;
  const linkedinNotice = params.get("linkedin");

  if (overview.isLoading) return <LoadingSpinner />;
  if (overview.error || !overview.data) return <ErrorText error={overview.error ?? new Error("Couldn't load the audit")} />;
  const o = overview.data;
  const hasAccounts = Object.keys(o.accounts).length > 0;
  const running = o.running;

  return (
    <>
      <Card>
        <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
          <div className="min-w-0">
            <h2 className="text-xl font-semibold text-slate-900">Social Media Audit</h2>
            <p className="mt-1 max-w-2xl text-sm text-slate-600">
              Analyses your LinkedIn, X and Reddit accounts with their official APIs: performance, content, engagement,
              consistency and competitors, scored out of 100 with AI recommendations. No metrics are invented; anything
              an API doesn't provide is marked unavailable.
            </p>
            {audit ? <p className="mt-1 text-xs text-slate-400">Showing the {viewingLatest ? "latest" : "selected"} audit · last {audit.range_days} days · completed {fmtDateTime(audit.completed_at)}</p> : null}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <label className="sr-only" htmlFor="sma-range">Date range</label>
            <select id="sma-range" value={range} onChange={(e) => setRange(Number(e.target.value))}
              className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm text-slate-700 focus:border-slate-400 focus:outline-none">
              {o.limits.range_days.map((d) => <option key={d} value={d}>Last {d} days</option>)}
            </select>
            <label className="flex items-center gap-1.5 text-xs text-slate-500" title="Ignore cached data (cached for 6 hours) and fetch fresh numbers from the APIs">
              <input type="checkbox" checked={force} onChange={(e) => setForce(e.target.checked)} className="rounded border-slate-300" />
              Re-fetch data
            </label>
            <Button onClick={() => run.mutate()} loading={run.isPending} disabled={!hasAccounts || !!running}>
              <RefreshCw size={14} /> {latest ? "Refresh audit" : "Run audit"}
            </Button>
            <ExportMenu auditId={audit?.status === "completed" ? audit.id : null} />
          </div>
        </div>
        <ErrorText error={run.error} />
        {linkedinNotice ? (
          <div className="mt-3">
            <Note tone={linkedinNotice === "connected" ? "emerald" : "amber"}>
              {linkedinNotice === "connected" ? "LinkedIn connected. Run the audit to pull your page data."
                : `LinkedIn connection failed (${params.get("reason") ?? "unknown"}). Check the app's credentials and permissions, then try again.`}
              <button type="button" className="ml-2 text-xs font-semibold underline" onClick={() => { params.delete("linkedin"); params.delete("reason"); setParams(params, { replace: true }); }}>Dismiss</button>
            </Note>
          </div>
        ) : null}
        {running ? (
          <div className="mt-3"><Note><span className="inline-flex items-center gap-2"><Loader2 size={16} className="animate-spin" />
            Audit running (last {running.range_days} days): fetching data, analysing and scoring. This usually takes 1–2 minutes; you can leave this page.</span></Note></div>
        ) : null}
        {!running && o.last_failed ? (
          <div className="mt-3"><Note tone="amber">The last audit failed: {o.last_failed.error || "unknown error"}</Note></div>
        ) : null}
        {o.unsupported_links.length ? (
          <p className="mt-3 text-xs text-slate-400">Not included yet: {o.unsupported_links.join(", ")} (this audit covers LinkedIn, X and Reddit).</p>
        ) : null}
      </Card>

      {!hasAccounts ? (
        <Card><Note tone="amber">Add a LinkedIn, X or Reddit link to this project first, using <strong>Edit</strong> next to the social links in the header above.</Note></Card>
      ) : null}

      {!audit && hasAccounts && !running ? (
        <Card>
          <div className="py-6 text-center">
            <p className="text-lg font-semibold text-slate-900">No audit yet</p>
            <p className="mx-auto mt-1 max-w-md text-sm text-slate-500">Check the connected accounts below, add competitors if you like, then run your first audit.</p>
            <div className="mt-4 flex justify-center"><Button onClick={() => run.mutate()} loading={run.isPending}><RefreshCw size={14} /> Run first audit</Button></div>
          </div>
        </Card>
      ) : null}

      {!viewingLatest && older.isLoading ? <LoadingSpinner /> : null}

      {audit?.result ? (
        <>
          <ScoreOverview audit={audit} />
          <PlatformCards audit={audit} selected={active} onSelect={setPlatform} />
          {audit.result.missing_platforms.length ? (
            <p className="text-xs text-slate-400">No link for: {audit.result.missing_platforms.map((p) => PLATFORM_META[p].name).join(", ")}.</p>
          ) : null}
          {active && audit.result.platforms[active] ? (
            <PlatformSection key={`${audit.id}-${active}`} data={audit.result.platforms[active]!} ai={audit.result.ai}
              delta={audit.result.comparison?.platform_deltas?.[active]} />
          ) : null}
          <RecommendationsSection ai={audit.result.ai} error={audit.result.ai_error} />
        </>
      ) : null}

      <CompetitorsSection projectId={project.id} competitors={o.competitors} result={audit?.result ?? null} max={o.limits.max_competitors} />
      <ConnectionsPanel projectId={project.id} overview={o} />
      <HistoryCard overview={o} viewingId={audit?.id ?? null} onView={(id) => setViewingId(id === latest?.id ? null : id)} />
      <SourceLegend />
    </>
  );
}

export function SocialMediaAuditPage() {
  return <ProjectGrowthLayout>{(project) => <AuditBody project={project} />}</ProjectGrowthLayout>;
}
