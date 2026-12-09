import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ExternalLink, Trash2 } from "lucide-react";
import { addCompetitor, deleteCompetitor, type AuditResult, type Competitor } from "../../api/sma";
import { normalizeUrl, urlInputProps } from "../../utils/url";
import { Button, Card, ErrorText, Note, inputClass } from "../growth/ui";
import { PLATFORM_META, SectionTitle, SourceBadge, fmt } from "./parts";

export function CompetitorsSection({ projectId, competitors, result, max }: {
  projectId: number; competitors: Competitor[]; result: AuditResult | null; max: number;
}) {
  const qc = useQueryClient();
  const [url, setUrl] = useState("");
  const [label, setLabel] = useState("");
  const refresh = () => qc.invalidateQueries({ queryKey: ["sma", projectId] });
  const add = useMutation({
    mutationFn: () => addCompetitor(projectId, normalizeUrl(url), label.trim()),
    onSuccess: () => { setUrl(""); setLabel(""); refresh(); },
  });
  const remove = useMutation({ mutationFn: (id: number) => deleteCompetitor(projectId, id), onSuccess: refresh });
  const analysed = new Map((result?.competitors ?? []).map((c) => [c.id, c]));
  const full = competitors.length >= max;

  const ownRows = Object.values(result?.platforms ?? {})
    .filter((p) => p && p.source !== "unavailable")
    .map((p) => ({ name: `You (${PLATFORM_META[p!.platform].name})`, posts: p!.consistency?.avg_per_week ?? 0, engagement: p!.content.avg_engagement ?? 0 }));
  const compRows = (result?.competitors ?? []).filter((c) => c.summary)
    .map((c) => ({ name: c.label || c.handle, posts: c.summary!.avg_per_week, engagement: c.summary!.avg_engagement ?? 0 }));
  const chart = [...ownRows, ...compRows];

  return (
    <Card>
      <SectionTitle right={<span className="text-xs text-slate-400">{competitors.length}/{max} competitors · public data only</span>}>Competitor analysis</SectionTitle>
      <form className="grid grid-cols-1 gap-2 sm:grid-cols-[2fr_1fr_auto]"
        onSubmit={(e) => { e.preventDefault(); if (url.trim() && !full && !add.isPending) add.mutate(); }}>
        <input className={inputClass} {...urlInputProps} aria-label="Competitor profile URL" placeholder="x.com/competitor, reddit.com/r/... or linkedin.com/company/..."
          value={url} onChange={(e) => setUrl(e.target.value)} disabled={full} />
        <input className={inputClass} aria-label="Competitor name" placeholder="Name (optional)" value={label} onChange={(e) => setLabel(e.target.value)} disabled={full} />
        <Button type="submit" loading={add.isPending} disabled={!url.trim() || full}>Add competitor</Button>
      </form>
      {full ? <p className="mt-2 text-xs text-slate-500">Maximum of {max} reached. Remove one to add another.</p> : null}
      <ErrorText error={add.error || remove.error} />
      <p className="mt-2 text-xs text-slate-400">
        Only public information is analysed. We never access competitors' private analytics; LinkedIn doesn't share other companies' page data at all.
      </p>

      {competitors.length ? (
        <div className="mt-5 overflow-x-auto rounded-2xl border border-slate-100">
          <table className="w-full min-w-[720px] text-left text-sm">
            <thead className="bg-slate-50 text-[11px] uppercase tracking-wide text-slate-400">
              <tr>
                <th className="px-3 py-2">Competitor</th><th className="px-3 py-2 text-right">Posts/week</th>
                <th className="px-3 py-2 text-right">Avg engagement</th><th className="px-3 py-2">Formats</th>
                <th className="px-3 py-2">Themes & positioning</th><th className="px-3 py-2" />
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 align-top">
              {competitors.map((c) => {
                const r = analysed.get(c.id);
                const s = r?.summary;
                return (
                  <tr key={c.id}>
                    <td className="px-3 py-2">
                      <a href={c.url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 font-medium text-slate-800 hover:underline">
                        {c.label || c.handle} <ExternalLink size={11} />
                      </a>
                      <div className="mt-1 flex items-center gap-1.5 text-xs text-slate-400">
                        {PLATFORM_META[c.platform].name} {r ? <SourceBadge source={r.source} /> : <span>· not analysed yet</span>}
                      </div>
                      {r?.errors?.length ? <p className="mt-1 max-w-[220px] text-xs text-amber-700">{r.errors[0]}</p> : null}
                    </td>
                    <td className="px-3 py-2 text-right font-semibold">{s ? fmt(s.avg_per_week) : "—"}</td>
                    <td className="px-3 py-2 text-right font-semibold">{s ? fmt(s.avg_engagement) : "—"}</td>
                    <td className="px-3 py-2 text-xs text-slate-600">{s?.formats.length ? s.formats.map((f) => `${f.format} ${Math.round(f.share)}%`).join(", ") : r?.ai?.formats ?? "—"}</td>
                    <td className="max-w-[320px] px-3 py-2 text-xs text-slate-600">
                      {r?.ai?.themes?.length ? <p><span className="font-semibold text-slate-700">Themes:</span> {r.ai.themes.join(", ")}</p> : null}
                      {r?.ai?.positioning ? <p className="mt-1"><span className="font-semibold text-slate-700">Positioning:</span> {r.ai.positioning}</p> : null}
                      {r?.ai?.engagement_note ? <p className="mt-1 text-slate-500">{r.ai.engagement_note}</p> : null}
                      {r?.ai ? <span className="mt-1 inline-block"><SourceBadge source="ai" /></span> : !r ? "Run the audit to analyse." : null}
                    </td>
                    <td className="px-3 py-2 text-right">
                      <button type="button" onClick={() => remove.mutate(c.id)} aria-label={`Remove ${c.label || c.handle}`}
                        className="rounded-lg p-1.5 text-slate-400 hover:bg-red-50 hover:text-red-600"><Trash2 size={14} /></button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : <div className="mt-4"><Note>No competitors yet. Add up to {max} public profile URLs to compare posting frequency, engagement and content.</Note></div>}

      {chart.length > 1 ? (
        <div className="mt-6 min-w-0">
          <h3 className="mb-2 text-sm font-semibold text-slate-900">You vs competitors</h3>
          <ResponsiveContainer width="100%" height={260}>
            <BarChart data={chart} margin={{ left: -16, right: 8 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" />
              <XAxis dataKey="name" tick={{ fontSize: 11 }} interval={0} />
              <YAxis yAxisId="left" tick={{ fontSize: 12 }} />
              <YAxis yAxisId="right" orientation="right" tick={{ fontSize: 12 }} />
              <Tooltip formatter={(v: number, n: string) => [fmt(v), n]} />
              <Legend />
              <Bar yAxisId="left" dataKey="posts" name="Posts / week" fill="#94a3b8" radius={[6, 6, 0, 0]} />
              <Bar yAxisId="right" dataKey="engagement" name="Avg engagement / post" fill="#4f46e5" radius={[6, 6, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
          <p className="text-xs text-slate-400">Engagement compares public interaction counts; audiences differ in size, so read it as an indicator, not a ranking.</p>
        </div>
      ) : null}
    </Card>
  );
}
