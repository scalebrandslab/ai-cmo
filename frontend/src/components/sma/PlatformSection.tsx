import { useState } from "react";
import {
  Bar, BarChart, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { AlertTriangle, ExternalLink, Info, TrendingDown, TrendingUp, X } from "lucide-react";
import type { AiAnalysis, PlatformResult, SmaPost } from "../../api/sma";
import { useEscapeKey } from "../../hooks/useEscapeKey";
import { Card, Note } from "../growth/ui";
import { CATEGORY_META, CATEGORY_ORDER, DeltaBadge, PLATFORM_META, ProvisionalBadge, ScoreBar, SectionTitle,
  SourceBadge, StatTile, fmt, fmtDateTime, fmtDay } from "./parts";

function PostModal({ post, onClose }: { post: SmaPost; onClose: () => void }) {
  useEscapeKey(onClose);
  const rows: [string, number | null][] = [
    ["Likes / reactions", post.likes], ["Comments", post.comments], ["Shares / reposts", post.shares],
    ["Impressions", post.impressions], ["Clicks", post.clicks], ["Total engagement", post.engagement],
  ];
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4" role="dialog" aria-modal="true"
      aria-label="Post details" onClick={onClose}>
      <div className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-3xl bg-white p-6 shadow-2xl" onClick={(e) => e.stopPropagation()}>
        <div className="mb-3 flex items-start justify-between gap-3">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-400">{post.format} · {fmtDateTime(post.date)}</p>
            <h3 className="mt-1 text-base font-semibold text-slate-900">Post details</h3>
          </div>
          <button type="button" onClick={onClose} aria-label="Close" className="rounded-xl p-2 text-slate-400 hover:bg-slate-100 hover:text-slate-700">
            <X size={16} />
          </button>
        </div>
        <p className="whitespace-pre-line rounded-2xl bg-slate-50 p-4 text-sm leading-6 text-slate-800">{post.text || "(no text)"}</p>
        <dl className="mt-4 grid grid-cols-2 gap-3">
          {rows.map(([label, value]) => (
            <div key={label} className="rounded-xl border border-slate-100 px-3 py-2">
              <dt className="text-[11px] font-semibold uppercase tracking-wide text-slate-400">{label}</dt>
              <dd className="text-lg font-bold text-slate-900">{value == null ? <span className="text-sm font-medium text-slate-400">Not available</span> : fmt(value)}</dd>
            </div>
          ))}
          <div className="col-span-2 rounded-xl border border-slate-100 px-3 py-2">
            <dt className="text-[11px] font-semibold uppercase tracking-wide text-slate-400">Engagement rate</dt>
            <dd className="text-lg font-bold text-slate-900">{post.engagement_rate == null ? <span className="text-sm font-medium text-slate-400">Not available (no impressions or followers)</span> : `${fmt(post.engagement_rate)}%`}</dd>
          </div>
        </dl>
        {post.url ? (
          <a href={post.url} target="_blank" rel="noopener noreferrer" className="mt-4 inline-flex items-center gap-1 text-sm font-semibold text-slate-700 hover:text-slate-900">
            Open the post <ExternalLink size={14} />
          </a>
        ) : null}
      </div>
    </div>
  );
}

function PostTable({ title, posts, onOpen, tone }: { title: string; posts: SmaPost[]; onOpen: (p: SmaPost) => void; tone: "good" | "bad" }) {
  return (
    <div className="min-w-0">
      <h3 className={`mb-2 text-sm font-semibold ${tone === "good" ? "text-emerald-700" : "text-red-700"}`}>{title}</h3>
      {!posts.length ? <p className="text-sm text-slate-400">No posts in this period.</p> : (
        <div className="overflow-x-auto rounded-2xl border border-slate-100">
          <table className="w-full min-w-[420px] text-left text-sm">
            <thead className="bg-slate-50 text-[11px] uppercase tracking-wide text-slate-400">
              <tr><th className="px-3 py-2">Post</th><th className="px-3 py-2 text-right">Eng.</th><th className="px-3 py-2 text-right">Rate</th><th className="px-3 py-2">Format</th></tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {posts.map((p) => (
                <tr key={p.id} onClick={() => onOpen(p)} className="cursor-pointer hover:bg-slate-50" tabIndex={0}
                  onKeyDown={(e) => { if (e.key === "Enter") onOpen(p); }} aria-label={`Open post from ${fmtDay(p.date)}`}>
                  <td className="max-w-[260px] px-3 py-2">
                    <p className="truncate text-slate-800">{p.text || "(no text)"}</p>
                    <p className="text-xs text-slate-400">{fmtDay(p.date)}</p>
                  </td>
                  <td className="px-3 py-2 text-right font-semibold text-slate-900">{fmt(p.engagement)}</td>
                  <td className="px-3 py-2 text-right text-slate-600">{p.engagement_rate == null ? "—" : `${fmt(p.engagement_rate)}%`}</td>
                  <td className="px-3 py-2 capitalize text-slate-500">{p.format}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function CategoryList({ data }: { data: PlatformResult }) {
  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
      {CATEGORY_ORDER.map((key) => {
        const c = data.scores.categories[key];
        return (
          <div key={key} className="rounded-2xl border border-slate-100 p-3" title={c?.reasons.join("\n")}>
            <p className="truncate text-xs font-semibold text-slate-500">{CATEGORY_META[key].label}</p>
            <p className="mt-1 text-lg font-bold text-slate-900">{c?.score ?? "—"}<span className="text-xs font-medium text-slate-400"> /100</span></p>
            <ScoreBar score={c?.score ?? null} />
            {c?.score == null ? <p className="mt-1 text-[11px] text-slate-400">Not enough data</p> : c.provisional ? <p className="mt-1 text-[11px] text-amber-600">Provisional</p> : null}
          </div>
        );
      })}
    </div>
  );
}

export function PlatformSection({ data, ai, delta }: {
  data: PlatformResult;
  ai: AiAnalysis | null;
  delta?: { followers: number | null; avg_engagement: number | null; avg_per_week: number | null };
}) {
  const [open, setOpen] = useState<SmaPost | null>(null);
  const meta = PLATFORM_META[data.platform];
  const a = data.account ?? {};
  const av = data.availability ?? {};
  const c = data.content;
  const e = data.engagement;
  const cons = data.consistency;
  const unavailable = data.source === "unavailable";
  const topics = (ai?.topics ?? []).filter((t) => t.platform === data.platform);
  const weekly = (e?.weekly ?? []).map((w) => ({ ...w, label: fmtDay(w.week) }));
  const weekday = cons?.by_weekday ? Object.entries(cons.by_weekday).map(([day, posts]) => ({ day, posts })) : [];

  return (
    <div className="space-y-6">
      {/* A. Account overview */}
      <Card>
        <SectionTitle right={<div className="flex items-center gap-2"><SourceBadge source={data.source} /><ProvisionalBadge show={!!data.scores.overall.provisional && !unavailable} /></div>}>
          <span className="flex flex-wrap items-center gap-2">
            <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ backgroundColor: meta.color }} aria-hidden />
            {meta.name} · Account overview
          </span>
        </SectionTitle>
        <div className="mb-4 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-slate-500">
          <a href={data.url} target="_blank" rel="noopener noreferrer" className="inline-flex max-w-full items-center gap-1 font-medium text-slate-700 hover:text-slate-900">
            <span className="truncate">{a.name || data.handle}</span> <ExternalLink size={12} className="shrink-0" />
          </a>
          <span>Last synced {fmtDateTime(data.synced_at)}{data.from_cache ? " (cached)" : ""}</span>
        </div>
        {data.errors.map((err) => (
          <div key={err} className="mb-3"><Note tone="amber"><span className="inline-flex items-start gap-2"><AlertTriangle size={16} className="mt-0.5 shrink-0" />{err}</span></Note></div>
        ))}
        {!unavailable ? (
          <>
            <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
              <StatTile label="Followers" value={fmt(a.followers)} source={av.followers} delta={<DeltaBadge value={delta?.followers} />}
                hint={a.followers == null && a.karma != null ? `Karma ${fmt(a.karma)}` : undefined} />
              <StatTile label="Total posts" value={fmt(a.total_posts)} source={av.total_posts} />
              <StatTile label="Impressions" value={fmt(a.impressions ?? e?.impressions)} source={av.impressions} />
              <StatTile label="Reach" value={fmt(a.reach)} source={av.reach} />
              <StatTile label="Profile visits" value={fmt(a.profile_visits)} source={av.profile_visits} />
              <StatTile label="Engagement rate" value={c?.avg_engagement_rate == null ? "—" : `${fmt(c.avg_engagement_rate)}%`}
                source={c?.avg_engagement_rate == null ? "unavailable" : data.source === "manual" ? "manual" : "api"} hint="Average per post" />
            </div>
            <div className="mt-4"><CategoryList data={data} /></div>
            {data.warnings.length ? (
              <ul className="mt-4 space-y-1 text-xs text-slate-400">
                {data.warnings.map((w) => <li key={w} className="flex items-start gap-1.5"><Info size={12} className="mt-0.5 shrink-0" />{w}</li>)}
              </ul>
            ) : null}
          </>
        ) : null}
      </Card>

      {!unavailable && c ? (
        <>
          {/* B. Content performance */}
          <Card>
            <SectionTitle right={<span className="text-xs text-slate-400">{c.post_count} post(s) in period · click a post for details</span>}>Content performance</SectionTitle>
            <div className="mb-5 grid grid-cols-2 gap-3 md:grid-cols-4">
              <StatTile label="Avg engagement / post" value={fmt(c.avg_engagement)} delta={<DeltaBadge value={delta?.avg_engagement} />} />
              <StatTile label="Median engagement" value={fmt(c.median_engagement)} />
              <StatTile label="Best format" value={<span className="capitalize">{c.best_format ?? "—"}</span>} />
              <StatTile label="Trend" value={
                e?.trend === "up" ? <span className="inline-flex items-center gap-1 text-emerald-700"><TrendingUp size={18} />Up</span>
                  : e?.trend === "down" ? <span className="inline-flex items-center gap-1 text-red-700"><TrendingDown size={18} />Down</span>
                    : e?.trend === "flat" ? "Flat" : "—"} hint="Avg engagement, first vs last active week" />
            </div>
            <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
              <PostTable title="Top 5 posts" posts={c.top_posts} onOpen={setOpen} tone="good" />
              <PostTable title="Bottom 5 posts" posts={c.bottom_posts} onOpen={setOpen} tone="bad" />
            </div>
            <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
              <div className="min-w-0">
                <h3 className="mb-2 text-sm font-semibold text-slate-900">Content format analysis</h3>
                {c.formats.length ? (
                  <ResponsiveContainer width="100%" height={220}>
                    <BarChart data={c.formats} margin={{ left: -16, right: 8 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" />
                      <XAxis dataKey="format" tick={{ fontSize: 12 }} tickFormatter={(v: string) => v.charAt(0).toUpperCase() + v.slice(1)} />
                      <YAxis tick={{ fontSize: 12 }} />
                      <Tooltip
                        formatter={(v: number) => [fmt(v), "Avg engagement / post"]}
                        labelFormatter={(label: string, payload) => {
                          const row = payload?.[0]?.payload as { count?: number; share?: number } | undefined;
                          return `${label} · ${row?.count ?? 0} post(s) (${fmt(row?.share ?? 0, 0)}%)`;
                        }}
                      />
                      <Bar dataKey="avg_engagement" fill={meta.color} radius={[6, 6, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                ) : <p className="text-sm text-slate-400">No format data.</p>}
                {c.formats.length ? (
                  <p className="mt-1 text-xs text-slate-400">
                    Posts per format: {c.formats.map((f) => `${f.format} ${f.count}`).join(" · ")}
                  </p>
                ) : null}
              </div>
              <div className="min-w-0">
                <h3 className="mb-2 flex items-center gap-2 text-sm font-semibold text-slate-900">Best-performing topics {topics.length ? <SourceBadge source="ai" /> : null}</h3>
                {topics.length ? (
                  <ul className="space-y-2">
                    {topics.map((t) => (
                      <li key={t.topic} className="rounded-xl border border-slate-100 px-3 py-2 text-sm">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-medium text-slate-800">{t.topic}</span>
                          <span className={`text-xs font-semibold ${t.performance.startsWith("above") ? "text-emerald-700" : t.performance.startsWith("below") ? "text-red-700" : "text-slate-500"}`}>{t.performance}</span>
                        </div>
                        <p className="text-xs text-slate-500">{t.posts} post(s) · {t.evidence}</p>
                      </li>
                    ))}
                  </ul>
                ) : c.keywords.length ? (
                  <>
                    <p className="mb-2 text-xs text-slate-400">Most used terms (AI topic labels appear when AI analysis is available):</p>
                    <div className="flex flex-wrap gap-2">
                      {c.keywords.map((k) => (
                        <span key={k.term} className="rounded-full bg-slate-100 px-3 py-1 text-xs text-slate-700" title={`${k.posts} posts · avg engagement ${k.avg_engagement}`}>
                          {k.term} <span className="text-slate-400">· {fmt(k.avg_engagement, 1)}</span>
                        </span>
                      ))}
                    </div>
                  </>
                ) : <p className="text-sm text-slate-400">Not enough posts to find topics.</p>}
              </div>
            </div>
          </Card>

          {/* C. Engagement analysis */}
          <Card>
            <SectionTitle>Engagement analysis</SectionTitle>
            <div className="mb-5 grid grid-cols-2 gap-3 md:grid-cols-5">
              <StatTile label="Likes / reactions" value={fmt(e?.likes)} source={av.likes} />
              <StatTile label="Comments" value={fmt(e?.comments)} source={av.comments} />
              <StatTile label="Shares / reposts" value={fmt(e?.shares)} source={av.shares} />
              <StatTile label="Engagement rate" value={e?.avg_engagement_rate == null ? "—" : `${fmt(e.avg_engagement_rate)}%`} />
              <StatTile label="Comment share" value={e?.comment_share == null ? "—" : `${fmt(e.comment_share, 1)}%`} hint="Comments / all interactions" />
            </div>
            <h3 className="mb-2 text-sm font-semibold text-slate-900">Weekly posts and engagement</h3>
            {weekly.some((w) => w.posts) ? (
              <ResponsiveContainer width="100%" height={260}>
                <ComposedChart data={weekly} margin={{ left: -16, right: 8 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" />
                  <XAxis dataKey="label" tick={{ fontSize: 12 }} />
                  <YAxis yAxisId="left" tick={{ fontSize: 12 }} allowDecimals={false} />
                  <YAxis yAxisId="right" orientation="right" tick={{ fontSize: 12 }} />
                  <Tooltip formatter={(v: number, n: string) => [fmt(v), n === "posts" ? "Posts" : "Avg engagement / post"]} />
                  <Bar yAxisId="left" dataKey="posts" fill="#cbd5e1" radius={[6, 6, 0, 0]} />
                  <Line yAxisId="right" dataKey="avg_engagement" stroke={meta.color} strokeWidth={2} dot={{ r: 3 }} />
                </ComposedChart>
              </ResponsiveContainer>
            ) : <p className="text-sm text-slate-400">No posts in this period, so there's no trend to show.</p>}
          </Card>

          {/* D. Posting consistency */}
          <Card>
            <SectionTitle right={cons?.manual ? <SourceBadge source="manual" /> : null}>Posting consistency</SectionTitle>
            {!cons ? <p className="text-sm text-slate-400">Posting history isn't available for this account.</p> : (
              <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
                <div>
                  <div className="grid grid-cols-2 gap-3">
                    <StatTile label="Posts in period" value={fmt(cons.total_posts)} hint={`Last ${cons.range_days} days`} />
                    <StatTile label="Avg posts / week" value={fmt(cons.avg_per_week)} delta={<DeltaBadge value={delta?.avg_per_week} />} />
                    <StatTile label="Recommended" value={`${fmt(cons.recommended_per_week)}/wk`} hint={cons.frequency_label} />
                    <StatTile label="Longest gap" value={cons.longest_gap_days == null ? "—" : `${fmt(cons.longest_gap_days, 1)} days`}
                      hint={cons.regularity == null ? undefined : `Regularity ${Math.round(cons.regularity * 100)}%`} />
                  </div>
                  {cons.gaps.length ? (
                    <div className="mt-4">
                      <h3 className="mb-2 text-sm font-semibold text-slate-900">Posting gaps (7+ days)</h3>
                      <ul className="space-y-1 text-sm text-slate-600">
                        {cons.gaps.map((g) => <li key={g.from}>{fmtDay(g.from)} → {fmtDay(g.to)}: <span className="font-semibold">{fmt(g.days, 1)} days</span></li>)}
                      </ul>
                    </div>
                  ) : cons.manual ? null : <p className="mt-4 text-sm text-emerald-700">No gaps of 7 days or more. </p>}
                </div>
                <div className="min-w-0">
                  <h3 className="mb-2 text-sm font-semibold text-slate-900">Posts by weekday</h3>
                  {weekday.some((d) => d.posts) ? (
                    <ResponsiveContainer width="100%" height={200}>
                      <BarChart data={weekday} margin={{ left: -20, right: 8 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" />
                        <XAxis dataKey="day" tick={{ fontSize: 12 }} />
                        <YAxis tick={{ fontSize: 12 }} allowDecimals={false} />
                        <Tooltip />
                        <Bar dataKey="posts" fill={meta.color} radius={[6, 6, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  ) : <p className="text-sm text-slate-400">No dated posts in this period.</p>}
                </div>
              </div>
            )}
          </Card>
        </>
      ) : null}
      {open ? <PostModal post={open} onClose={() => setOpen(null)} /> : null}
    </div>
  );
}
