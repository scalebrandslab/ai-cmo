import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLink, PencilLine } from "lucide-react";
import {
  getSocialAudit, runSocialAudit, saveManualAudit,
  type AuditOwner, type SocialAudit,
} from "../../api/growth";
import { SOCIAL_PLATFORMS, type SocialLinks, type SocialPlatform } from "../../types";
import { BulletList, Button, Card, ErrorText, Note, ScoreBadge, fmtNum, inputClass } from "./ui";

const LABELS: Record<SocialPlatform, string> = {
  linkedin: "LinkedIn", x: "X", reddit: "Reddit", instagram: "Instagram", youtube: "YouTube",
};

const POST_PLACEHOLDERS = { title: "Post title / first line", url: "Link (optional)", likes: "Likes", comments: "Comments" } as const;

function ManualForm({ kind, ownerId, platform, initial, onDone }: {
  kind: AuditOwner; ownerId: number; platform: SocialPlatform; initial?: SocialAudit; onDone: () => void;
}) {
  const qc = useQueryClient();
  const m = initial?.metrics ?? {};
  const [form, setForm] = useState({
    followers: m.followers?.toString() ?? "",
    posts_per_week: m.posts_per_week?.toString() ?? "",
    posts_last_30d: m.posts_last_30d?.toString() ?? "",
    avg_engagement: m.avg_engagement?.toString() ?? "",
    notes: m.notes ?? "",
  });
  const [posts, setPosts] = useState(
    [0, 1, 2].map((i) => ({
      title: m.top_posts?.[i]?.title ?? "", url: m.top_posts?.[i]?.url ?? "",
      likes: m.top_posts?.[i]?.likes?.toString() ?? "", comments: m.top_posts?.[i]?.comments?.toString() ?? "",
    })),
  );
  const save = useMutation({
    mutationFn: () => saveManualAudit(kind, ownerId, platform, { ...form, top_posts: posts.filter((p) => p.title || p.url) }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["social-audit", kind, ownerId] });
      onDone();
    },
  });
  const field = (key: keyof typeof form, label: string, placeholder: string) => (
    <label className="flex flex-col gap-1 text-xs font-medium text-slate-500">
      {label}
      <input className={inputClass} value={form[key]} placeholder={placeholder} inputMode="decimal"
        onChange={(e) => setForm({ ...form, [key]: e.target.value })} />
    </label>
  );
  return (
    <div className="mt-4 rounded-2xl border border-slate-200 bg-slate-50/60 p-4">
      <p className="mb-3 text-sm font-semibold text-slate-700">Enter {LABELS[platform]} numbers (from the account's own insights page)</p>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
        {field("followers", "Followers", "12400")}
        {field("posts_per_week", "Posts per week", "2")}
        {field("posts_last_30d", "Posts in last 30 days", "8")}
        {field("avg_engagement", "Avg likes + comments per post", "85")}
      </div>
      <p className="mt-4 mb-2 text-xs font-medium text-slate-500">Best posts (optional)</p>
      <div className="space-y-2">
        {posts.map((p, i) => (
          <div key={i} className="grid grid-cols-1 gap-2 sm:grid-cols-[2fr_2fr_1fr_1fr]">
            {(["title", "url", "likes", "comments"] as const).map((k) => (
              <input key={k} className={inputClass} placeholder={POST_PLACEHOLDERS[k]} aria-label={`Best post ${i + 1}: ${POST_PLACEHOLDERS[k]}`}
                inputMode={k === "likes" || k === "comments" ? "numeric" : k === "url" ? "url" : undefined}
                value={p[k]} onChange={(e) => setPosts(posts.map((x, j) => (j === i ? { ...x, [k]: e.target.value } : x)))} />
            ))}
          </div>
        ))}
      </div>
      <label className="mt-3 flex flex-col gap-1 text-xs font-medium text-slate-500">
        Notes (what they post about, anything else useful)
        <textarea className={inputClass} rows={2} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} />
      </label>
      <div className="mt-3 flex gap-2">
        <Button onClick={() => save.mutate()} loading={save.isPending}>Save and score</Button>
        <Button variant="secondary" onClick={onDone}>Cancel</Button>
      </div>
      <ErrorText error={save.error} />
    </div>
  );
}

function AuditCard({ kind, ownerId, platform, url, audit }: {
  kind: AuditOwner; ownerId: number; platform: SocialPlatform; url: string; audit?: SocialAudit;
}) {
  const [editing, setEditing] = useState(false);
  const m = audit?.metrics ?? {};
  const r = audit?.report ?? {};
  const needsManual = !audit || audit.source === "needs_manual";
  return (
    <Card
      title={
        <span className="flex items-center gap-3">
          {LABELS[platform]}
          <ScoreBadge score={r.score} />
          {audit && audit.source !== "needs_manual" ? (
            <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-semibold uppercase text-slate-500">
              {audit.source === "manual" ? "entered manually" : "fetched automatically"}
            </span>
          ) : null}
        </span>
      }
      actions={editing ? null : <Button variant="secondary" onClick={() => setEditing(true)}><PencilLine size={14} /> Enter numbers manually</Button>}
    >
      <a href={url} target="_blank" rel="noopener noreferrer" className="inline-flex max-w-full items-center gap-1 text-sm text-slate-500 hover:text-slate-800">
        <span className="truncate">{url}</span> <ExternalLink size={12} className="shrink-0" />
      </a>
      {audit?.error ? <div className="mt-3"><Note tone="amber">{audit.error}</Note></div> : null}
      {!audit ? <div className="mt-3"><Note>Not audited yet. Click "Run audit".</Note></div> : null}

      {!needsManual && (
        <>
          <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
            {[
              ["Followers", fmtNum(m.followers)],
              ["Posts / week", fmtNum(m.posts_per_week)],
              ["Avg engagement", fmtNum(m.avg_engagement)],
              ["Engagement rate", m.engagement_rate != null ? `${m.engagement_rate}%` : "—"],
            ].map(([label, value]) => (
              <div key={label} className="rounded-2xl bg-slate-50 px-4 py-3">
                <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-400">{label}</p>
                <p className="mt-1 text-xl font-bold text-slate-900">{value}</p>
              </div>
            ))}
          </div>
          {m.notes ? <p className="mt-2 text-xs text-slate-400">{m.notes}</p> : null}

          {r.summary ? <p className="mt-4 text-sm text-slate-700">{r.summary}</p> : null}
          <div className="mt-4 grid grid-cols-1 gap-6 lg:grid-cols-3">
            <div>
              <h3 className="mb-2 text-sm font-semibold text-slate-900">Best posts</h3>
              {m.top_posts?.length ? (
                <ol className="space-y-2 text-sm">
                  {m.top_posts.map((p, i) => (
                    <li key={i} className="text-slate-700">
                      {p.url ? <a href={p.url} target="_blank" rel="noopener noreferrer" className="hover:underline">{p.title || p.url}</a> : p.title}
                      <span className="block text-xs text-slate-400">
                        {[p.likes != null && `${fmtNum(p.likes)} likes`, p.comments ? `${fmtNum(p.comments)} comments` : null,
                          p.views != null && `${fmtNum(p.views)} views`, p.date].filter(Boolean).join(" · ")}
                      </span>
                    </li>
                  ))}
                </ol>
              ) : <p className="text-sm text-slate-400">No post data</p>}
            </div>
            <div>
              <h3 className="mb-2 text-sm font-semibold text-slate-900">Main problems</h3>
              <BulletList items={r.problems} />
            </div>
            <div>
              <h3 className="mb-2 text-sm font-semibold text-slate-900">Top 3 fixes</h3>
              {r.fixes?.length ? (
                <ol className="list-decimal space-y-2 pl-5 text-sm text-slate-700">
                  {r.fixes.map((f, i) => <li key={i}><span className="font-semibold">{f.title}</span> — {f.detail}</li>)}
                </ol>
              ) : <p className="text-sm text-slate-400">No fixes yet</p>}
            </div>
          </div>
        </>
      )}
      {editing ? (
        <ManualForm kind={kind} ownerId={ownerId} platform={platform} initial={audit} onDone={() => setEditing(false)} />
      ) : null}
    </Card>
  );
}

export function SocialAuditPanel({ kind, ownerId, links }: { kind: AuditOwner; ownerId: number; links: SocialLinks }) {
  const qc = useQueryClient();
  const audits = useQuery({ queryKey: ["social-audit", kind, ownerId], queryFn: () => getSocialAudit(kind, ownerId) });
  const run = useMutation({
    mutationFn: () => runSocialAudit(kind, ownerId),
    onSuccess: (data) => qc.setQueryData(["social-audit", kind, ownerId], data),
  });
  const platforms = SOCIAL_PLATFORMS.filter((p) => links[p]);
  const byPlatform = new Map((audits.data?.audits ?? []).map((a) => [a.platform, a]));

  return (
    <div className="space-y-4">
      <Card
        title="Social media audit"
        actions={<Button onClick={() => run.mutate()} loading={run.isPending} disabled={!platforms.length}>Run audit</Button>}
      >
        <p className="text-sm text-slate-600">
          Reddit and YouTube stats are fetched automatically. LinkedIn, Instagram and X block automatic access, so
          enter their numbers from each account's insights page. Each account gets a score, its main problems and
          the top 3 fixes.
        </p>
        {!platforms.length ? <div className="mt-3"><Note tone="amber">Add social links in the header above first.</Note></div> : null}
        {run.isPending ? <div className="mt-3"><Note>Fetching stats and scoring each account. This can take a minute.</Note></div> : null}
        <ErrorText error={run.error || audits.error} />
      </Card>
      {platforms.map((p) => (
        <AuditCard key={p} kind={kind} ownerId={ownerId} platform={p} url={links[p]!} audit={byPlatform.get(p)} />
      ))}
    </div>
  );
}
