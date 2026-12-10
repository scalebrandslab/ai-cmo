import { CheckCircle2, CircleAlert, Lightbulb, MessageCircle, PenLine } from "lucide-react";
import type { ReactNode } from "react";
import type { AiAnalysis } from "../../api/sma";
import { Card, Note } from "../growth/ui";
import { PLATFORM_META, SectionTitle, SourceBadge } from "./parts";

function ListCard({ title, icon, items, tone }: { title: string; icon: ReactNode; items: string[]; tone: string }) {
  if (!items.length) return null;
  return (
    <div className={`rounded-2xl border p-4 ${tone}`}>
      <h3 className="mb-2 flex items-center gap-2 text-sm font-semibold">{icon}{title}</h3>
      <ul className="list-disc space-y-1.5 pl-5 text-sm">{items.map((x, i) => <li key={i}>{x}</li>)}</ul>
    </div>
  );
}

const IMPACT: Record<string, string> = {
  high: "bg-red-50 text-red-700 ring-red-200", medium: "bg-amber-50 text-amber-700 ring-amber-200", low: "bg-slate-100 text-slate-600 ring-slate-200",
};

export function RecommendationsSection({ ai, error }: { ai: AiAnalysis | null; error: string }) {
  if (!ai) {
    return (
      <Card>
        <SectionTitle right={<SourceBadge source="ai" />}>AI recommendations</SectionTitle>
        <Note tone="amber">{error || "AI recommendations will appear after the audit runs."}</Note>
      </Card>
    );
  }
  return (
    <Card>
      <SectionTitle right={<SourceBadge source="ai" />}>AI-powered recommendations</SectionTitle>
      <p className="-mt-2 mb-4 text-xs text-slate-400">Generated from the collected data above. Items marked "assumption" go beyond the data.</p>
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <ListCard title="Strengths" icon={<CheckCircle2 size={16} />} items={ai.strengths} tone="border-emerald-100 bg-emerald-50/40 text-emerald-900" />
        <ListCard title="Major weaknesses" icon={<CircleAlert size={16} />} items={ai.weaknesses} tone="border-red-100 bg-red-50/40 text-red-900" />
        <ListCard title="Content improvements" icon={<PenLine size={16} />} items={ai.content_suggestions} tone="border-slate-200 bg-white text-slate-800" />
        <ListCard title="Engagement improvements" icon={<MessageCircle size={16} />} items={ai.engagement_suggestions} tone="border-slate-200 bg-white text-slate-800" />
      </div>

      {ai.recommendations.length ? (
        <div className="mt-6">
          <h3 className="mb-3 text-sm font-semibold text-slate-900">Top {ai.recommendations.length} actions</h3>
          <ol className="grid grid-cols-1 gap-3 lg:grid-cols-2">
            {ai.recommendations.map((r, i) => (
              <li key={i} className="flex gap-3 rounded-2xl border border-slate-200 p-4">
                <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-slate-900 text-xs font-bold text-white">{i + 1}</span>
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="font-semibold text-slate-900">{r.title}</p>
                    {r.impact ? <span className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ring-1 ${IMPACT[r.impact] ?? IMPACT.low}`}>{r.impact} impact</span> : null}
                    {r.assumption ? <span className="rounded-full bg-amber-50 px-2 py-0.5 text-[10px] font-semibold uppercase text-amber-700 ring-1 ring-amber-200">assumption</span> : null}
                  </div>
                  <p className="mt-1 text-sm text-slate-700">{r.detail}</p>
                  {r.evidence ? <p className="mt-1 text-xs text-slate-400">Evidence: {r.evidence}</p> : null}
                </div>
              </li>
            ))}
          </ol>
        </div>
      ) : null}

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
        {ai.content_pillars.length ? (
          <div>
            <h3 className="mb-2 flex items-center gap-2 text-sm font-semibold text-slate-900"><Lightbulb size={16} />Recommended content pillars</h3>
            <ul className="space-y-2">
              {ai.content_pillars.map((p, i) => (
                <li key={i} className="rounded-xl border border-slate-100 p-3 text-sm">
                  <p className="font-semibold text-slate-800">{p.name}</p>
                  <p className="text-slate-600">{p.why}</p>
                  {p.example_post ? <p className="mt-1 text-xs italic text-slate-500">e.g. "{p.example_post}"</p> : null}
                </li>
              ))}
            </ul>
          </div>
        ) : null}
        {ai.posting_schedule.length ? (
          <div className="min-w-0">
            <h3 className="mb-2 text-sm font-semibold text-slate-900">Posting schedule</h3>
            <div className="overflow-x-auto rounded-xl border border-slate-100">
              <table className="w-full text-left text-sm">
                <thead className="bg-slate-50 text-[11px] uppercase tracking-wide text-slate-400"><tr><th className="px-3 py-2">Platform</th><th className="px-3 py-2">Per week</th><th className="px-3 py-2">Best days</th></tr></thead>
                <tbody className="divide-y divide-slate-100">
                  {ai.posting_schedule.map((s, i) => (
                    <tr key={i} className="align-top">
                      <td className="px-3 py-2 font-medium">{PLATFORM_META[s.platform as keyof typeof PLATFORM_META]?.name ?? s.platform}</td>
                      <td className="px-3 py-2">{s.posts_per_week}</td>
                      <td className="px-3 py-2 text-slate-600">{s.best_days?.join(", ")}{s.notes ? <p className="text-xs text-slate-400">{s.notes}</p> : null}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        ) : null}
      </div>

      {ai.plan_30_days.length ? (
        <div className="mt-6">
          <h3 className="mb-3 text-sm font-semibold text-slate-900">30-day improvement strategy</h3>
          <ol className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
            {ai.plan_30_days.map((w) => (
              <li key={w.week} className="rounded-2xl border border-indigo-100 bg-indigo-50/40 p-4">
                <p className="text-[11px] font-semibold uppercase tracking-wide text-indigo-600">Week {w.week}</p>
                <p className="mt-1 font-semibold text-slate-900">{w.focus}</p>
                <ul className="mt-2 list-disc space-y-1 pl-4 text-sm text-slate-700">{(w.actions ?? []).map((a, i) => <li key={i}>{a}</li>)}</ul>
              </li>
            ))}
          </ol>
        </div>
      ) : null}

      {ai.assumptions.length ? (
        <div className="mt-6"><Note tone="amber"><span className="font-semibold">Assumptions made:</span> {ai.assumptions.join(" · ")}</Note></div>
      ) : null}
    </Card>
  );
}
