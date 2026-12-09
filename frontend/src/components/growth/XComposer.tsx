import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, ExternalLink, PlugZap, Sparkles, XCircle } from "lucide-react";
import { draftXPosts, getXStatus, listXPosts, queueXPost, xConnectUrl, xDisconnect } from "../../api/x";
import { Button, Card, ErrorText, Note, inputClass } from "./ui";

const MAX = 280;

const STATUS_STYLE: Record<string, string> = {
  pending: "bg-amber-100 text-amber-800", approved: "bg-emerald-100 text-emerald-800",
  rejected: "bg-slate-100 text-slate-500", failed: "bg-red-100 text-red-700",
};

/** Write or AI-draft an X post, then queue it for approval on Review & Publish. Nothing posts directly. */
export function XComposer({ projectId }: { projectId: number }) {
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();
  const [text, setText] = useState("");
  const [topic, setTopic] = useState("");
  const status = useQuery({ queryKey: ["x-status"], queryFn: getXStatus });
  const posts = useQuery({ queryKey: ["x-posts", projectId], queryFn: () => listXPosts(projectId) });
  const connect = useMutation({ mutationFn: () => xConnectUrl(projectId), onSuccess: ({ url }) => { window.location.href = url; } });
  const disconnect = useMutation({ mutationFn: xDisconnect, onSuccess: () => qc.invalidateQueries({ queryKey: ["x-status"] }) });
  const draft = useMutation({ mutationFn: () => draftXPosts(projectId, topic.trim()) });
  const queue = useMutation({
    mutationFn: () => queueXPost(projectId, text.trim()),
    onSuccess: () => {
      setText("");
      qc.invalidateQueries({ queryKey: ["x-posts", projectId] });
      qc.invalidateQueries({ queryKey: ["approvals"] });
    },
  });

  const s = status.data;
  const connected = s?.state === "connected";
  const over = text.length > MAX;
  const notice = params.get("x");

  return (
    <Card
      title="Post to X"
      actions={
        connected ? (
          <span className="inline-flex items-center gap-2 text-sm">
            <span className="inline-flex items-center gap-1 font-semibold text-emerald-700"><CheckCircle2 size={16} />Connected{s?.username ? ` as @${s.username}` : ""}</span>
            <Button variant="secondary" onClick={() => disconnect.mutate()} loading={disconnect.isPending}>Disconnect</Button>
          </span>
        ) : (
          <Button onClick={() => connect.mutate()} loading={connect.isPending} disabled={s?.state === "not_configured"}>
            <PlugZap size={14} /> {s?.state === "expired" ? "Reconnect X" : "Connect X"}
          </Button>
        )
      }
    >
      {notice ? (
        <div className="mb-3">
          <Note tone={notice === "connected" ? "emerald" : "amber"}>
            {notice === "connected" ? "X connected. Posts you approve on Review & Publish will now publish to your account."
              : `X connection failed (${params.get("reason") ?? "unknown"}). Check the X app's OAuth 2.0 settings, then try again.`}
            <button type="button" className="ml-2 text-xs font-semibold underline"
              onClick={() => { params.delete("x"); params.delete("reason"); setParams(params, { replace: true }); }}>Dismiss</button>
          </Note>
        </div>
      ) : null}
      {s?.state === "not_configured" ? (
        <div className="mb-3">
          <Note tone="amber">
            <span className="flex items-start gap-2">
              <XCircle size={16} className="mt-0.5 shrink-0" />
              <span className="min-w-0">
                Add your X app's <strong>OAuth 2.0 Client ID and Client Secret</strong> in Settings → Twitter / X, then click Connect X.
                In the X app, set the callback URL to <code className="break-all rounded bg-white/70 px-1">{s.redirect_uri}</code>.
              </span>
            </span>
          </Note>
        </div>
      ) : null}

      <div className="grid grid-cols-1 gap-2 sm:grid-cols-[1fr_auto]">
        <input className={inputClass} aria-label="Topic for AI drafts" placeholder="Topic, e.g. why founders should repurpose one podcast into 30 clips"
          value={topic} onChange={(e) => setTopic(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && topic.trim() && !draft.isPending) draft.mutate(); }} />
        <Button variant="secondary" onClick={() => draft.mutate()} loading={draft.isPending} disabled={!topic.trim()}>
          <Sparkles size={14} /> Draft with AI
        </Button>
      </div>
      <ErrorText error={draft.error} />
      {draft.data?.posts.length ? (
        <div className="mt-3 space-y-2">
          <p className="text-xs font-medium text-slate-500">Pick a draft to edit it below:</p>
          {draft.data.posts.map((p, i) => (
            <button key={i} type="button" onClick={() => setText(p)}
              className="block w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-left text-sm text-slate-700 hover:border-slate-400">
              {p} <span className="text-xs text-slate-400">({p.length})</span>
            </button>
          ))}
        </div>
      ) : null}

      <label className="mt-4 block text-xs font-medium text-slate-500" htmlFor="x-post-text">Post</label>
      <textarea id="x-post-text" className={`${inputClass} mt-1`} rows={4} value={text} onChange={(e) => setText(e.target.value)}
        placeholder="Write your post…" />
      <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
        <span className={`text-xs font-semibold ${over ? "text-red-600" : text.length > MAX - 20 ? "text-amber-600" : "text-slate-400"}`}>
          {text.length}/{MAX}
        </span>
        <Button onClick={() => queue.mutate()} loading={queue.isPending} disabled={!text.trim() || over}>Queue for approval</Button>
      </div>
      <ErrorText error={queue.error} />
      <p className="mt-2 text-xs text-slate-400">
        Queued posts appear on <Link to="/approvals" className="font-semibold underline">Review &amp; Publish</Link>. They publish only when you
        approve them, with Auto Publish turned on in Settings and X connected.
      </p>

      {posts.data?.posts.length ? (
        <ul className="mt-4 divide-y divide-slate-100 border-t border-slate-100">
          {posts.data.posts.slice(0, 10).map((p) => {
            const url = (p.publish_result as { url?: string } | null)?.url;
            const error = (p.publish_result as { error?: string } | null)?.error;
            return (
              <li key={p.id} className="py-3 text-sm">
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <span className={`rounded-full px-2.5 py-0.5 font-semibold capitalize ${STATUS_STYLE[p.status] ?? "bg-slate-100"}`}>{p.status}</span>
                  {url ? <a href={url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 font-semibold text-emerald-700 hover:underline">View on X <ExternalLink size={11} /></a> : null}
                  {p.status === "failed" && error ? <span className="text-red-600">{error}</span> : null}
                </div>
                <p className="mt-1 whitespace-pre-line text-slate-800">{p.content}</p>
              </li>
            );
          })}
        </ul>
      ) : null}
      <ErrorText error={status.error || connect.error || disconnect.error} />
    </Card>
  );
}
