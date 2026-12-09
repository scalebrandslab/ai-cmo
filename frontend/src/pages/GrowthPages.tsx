import { useState } from "react";
import { Link } from "react-router";
import ReactMarkdown from "react-markdown";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, Download, ExternalLink, Trash2 } from "lucide-react";
import {
  deleteContent, downloadCarousel, findReplies, generateBlog, generateLinkedInPost, generateTopics,
  getLinkedIn, listBlogs, listReplies, updateContent, type ContentItem,
} from "../api/growth";
import { SocialAuditPanel } from "../components/growth/SocialAuditPanel";
import { XComposer } from "../components/growth/XComposer";
import { Button, Card, ErrorText, Note, ProjectGrowthLayout, fmtDate, inputClass } from "../components/growth/ui";
import type { Project } from "../types";

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <Button variant="secondary" onClick={() => { navigator.clipboard.writeText(text); setCopied(true); setTimeout(() => setCopied(false), 1500); }}>
      <Copy size={14} /> {copied ? "Copied" : "Copy"}
    </Button>
  );
}

const STATUS_STYLE: Record<string, string> = {
  pending: "bg-amber-100 text-amber-800", approved: "bg-emerald-100 text-emerald-800",
  rejected: "bg-slate-100 text-slate-500", failed: "bg-red-100 text-red-700",
  draft: "bg-slate-100 text-slate-600", published: "bg-emerald-100 text-emerald-800",
};
const StatusPill = ({ status }: { status: string }) => (
  <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold capitalize ${STATUS_STYLE[status] ?? "bg-slate-100"}`}>{status}</span>
);

// ---------------------------------------------------------------- Social audit
export function SocialAuditPage() {
  return (
    <ProjectGrowthLayout>
      {(project) => <SocialAuditPanel kind="projects" ownerId={project.id} links={project.social_links ?? {}} />}
    </ProjectGrowthLayout>
  );
}

// ---------------------------------------------------------------- Replies
function RepliesBody({ project }: { project: Project }) {
  const qc = useQueryClient();
  const replies = useQuery({ queryKey: ["replies", project.id], queryFn: () => listReplies(project.id) });
  const find = useMutation({
    mutationFn: () => findReplies(project.id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["replies", project.id] });
      qc.invalidateQueries({ queryKey: ["approvals"] });
    },
  });
  const result = find.data;
  return (
    <>
      <XComposer projectId={project.id} />
      <Card title="Reddit & X replies" actions={<Button onClick={() => find.mutate()} loading={find.isPending}>Find posts and draft replies</Button>}>
        <p className="text-sm text-slate-600">
          Finds recent posts where your ideal customers ask for help, and drafts genuinely helpful replies. Your product
          or a published blog is only mentioned when it really answers the question. <strong>Nothing is posted
          automatically</strong>: every draft goes to <Link to="/approvals" className="font-semibold underline">Review &amp; Publish</Link> for you to approve or reject.
        </p>
        {find.isPending ? <div className="mt-3"><Note>Searching and drafting. This can take a minute or two.</Note></div> : null}
        {result ? (
          <div className="mt-3 space-y-2">
            <Note tone={result.drafted.length ? "emerald" : "slate"}>
              Searched for: {result.queries.join(" · ")}. Found {result.found} new posts, drafted {result.drafted.length} replies,
              skipped {result.skipped} that weren't a good fit.
            </Note>
            {result.notes.map((n) => <Note key={n} tone="amber">{n}</Note>)}
          </div>
        ) : null}
        <ErrorText error={find.error} />
      </Card>
      <Card title="Drafted replies">
        {!replies.data?.replies.length ? <p className="text-sm text-slate-400">No drafts yet.</p> : (
          <ul className="divide-y divide-slate-100">
            {replies.data.replies.map((r) => (
              <li key={r.id} className="py-4">
                <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
                  <StatusPill status={r.status} />
                  <span className="font-semibold">{r.approval_type === "reddit_reply" ? "Reddit" : "X"} · {r.target_label}</span>
                  <a href={r.target_url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 hover:underline">
                    {r.title} <ExternalLink size={11} />
                  </a>
                </div>
                <p className="mt-2 whitespace-pre-line text-sm text-slate-800">{r.content}</p>
              </li>
            ))}
          </ul>
        )}
        <ErrorText error={replies.error} />
      </Card>
    </>
  );
}

export function RepliesPage() {
  return <ProjectGrowthLayout>{(project) => <RepliesBody project={project} />}</ProjectGrowthLayout>;
}

// ---------------------------------------------------------------- LinkedIn
function LinkedInPost({ post }: { post: ContentItem }) {
  const [pdfError, setPdfError] = useState<unknown>(null);
  const [downloading, setDownloading] = useState(false);
  const slides = post.data.slides ?? [];
  return (
    <Card
      title={<span>{post.title} {post.data.week_start ? <span className="text-sm font-normal text-slate-400">· week of {fmtDate(post.data.week_start)}</span> : null}</span>}
      actions={
        <>
          <CopyButton text={post.body} />
          <Button
            loading={downloading}
            onClick={async () => {
              setDownloading(true); setPdfError(null);
              try { await downloadCarousel(post); } catch (e) { setPdfError(e); } finally { setDownloading(false); }
            }}
          >
            <Download size={14} /> Carousel PDF ({slides.length} slides)
          </Button>
        </>
      }
    >
      <ErrorText error={pdfError} />
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div>
          <p className="whitespace-pre-line rounded-2xl bg-slate-50 p-4 text-sm leading-6 text-slate-800">{post.body}</p>
          {post.data.alt_hooks?.length ? (
            <div className="mt-3 text-sm text-slate-600">
              <p className="font-semibold text-slate-800">Alternative hooks</p>
              <ul className="list-disc pl-5">{post.data.alt_hooks.map((h, i) => <li key={i}>{h}</li>)}</ul>
            </div>
          ) : null}
          {post.data.claims_to_verify?.length ? (
            <div className="mt-3"><Note tone="amber"><strong>Check before posting:</strong> {post.data.claims_to_verify.join(" · ")}</Note></div>
          ) : null}
          {post.data.suggested_time ? <p className="mt-2 text-xs text-slate-400">Suggested time: {post.data.suggested_time}</p> : null}
        </div>
        <ol className="grid grid-cols-2 content-start gap-2 self-start sm:grid-cols-3" aria-label="Carousel slides preview">
          {slides.map((s, i) => (
            <li key={i} className={`flex aspect-[4/5] min-h-0 flex-col overflow-hidden rounded-xl p-3 text-xs ${s.kind === "body" ? "bg-slate-900 text-white" : "bg-amber-400 text-slate-900"}`}>
              <span className="truncate text-[9px] uppercase tracking-wide opacity-70">{s.kicker}</span>
              <span className="mt-1 line-clamp-4 font-bold leading-tight">{s.title.replace(/\*\*/g, "")}</span>
              {s.body ? <span className="mt-1 line-clamp-4 text-[11px] leading-snug opacity-80">{s.body.replace(/\*\*/g, "")}</span> : null}
              <span className="mt-auto pt-1 text-right text-[9px] opacity-60">{i + 1}/{slides.length}</span>
            </li>
          ))}
        </ol>
      </div>
    </Card>
  );
}

function LinkedInBody({ project }: { project: Project }) {
  const qc = useQueryClient();
  const data = useQuery({ queryKey: ["linkedin", project.id], queryFn: () => getLinkedIn(project.id) });
  const refresh = () => qc.invalidateQueries({ queryKey: ["linkedin", project.id] });
  const [custom, setCustom] = useState("");
  const nextPost = useMutation({ mutationFn: (topicId?: number) => generateLinkedInPost(project.id, topicId ? { topic_id: topicId } : {}), onSuccess: refresh });
  const customPost = useMutation({ mutationFn: () => generateLinkedInPost(project.id, { topic: custom }), onSuccess: () => { setCustom(""); refresh(); } });
  const topics = useMutation({ mutationFn: () => generateTopics(project.id), onSuccess: refresh });
  const topicList = data.data?.topics ?? [];
  const next = topicList.find((t) => !t.content_item_id);
  const busy = nextPost.isPending || customPost.isPending;

  return (
    <>
      <Card
        title="LinkedIn: weekly post + carousel"
        actions={<Button onClick={() => nextPost.mutate(undefined)} loading={nextPost.isPending} disabled={busy}>Generate next week's post</Button>}
      >
        <p className="text-sm text-slate-600">
          For business owners who haven't yet realised podcasts and short-form video can grow their business. Each post
          comes with a 7–9 slide carousel you can download as a PDF. {next ? <>Next up: <strong>{next.topic}</strong> (week of {fmtDate(next.week_start)}).</> : "A topic list is created automatically the first time."}
        </p>
        {busy ? <div className="mt-3"><Note>Writing the post and slides. This takes about a minute.</Note></div> : null}
        <div className="mt-4 flex flex-col gap-2 sm:flex-row">
          <input className={inputClass} placeholder="Or write about a specific topic…" value={custom} onChange={(e) => setCustom(e.target.value)} />
          <Button variant="secondary" onClick={() => customPost.mutate()} loading={customPost.isPending} disabled={!custom.trim() || busy}>Generate</Button>
        </div>
        <ErrorText error={nextPost.error || customPost.error} />
      </Card>

      {(data.data?.posts ?? []).map((p) => <LinkedInPost key={p.id} post={p} />)}

      <Card title="Weekly topic list" actions={<Button variant="secondary" onClick={() => topics.mutate()} loading={topics.isPending}>Add 8 more weeks</Button>}>
        {!topicList.length ? <p className="text-sm text-slate-400">No topics yet.</p> : (
          <div className="overflow-x-auto"><table className="w-full min-w-[480px] text-left text-sm">
            <thead className="text-xs uppercase text-slate-400"><tr><th className="py-2">Week of</th><th>Topic</th><th /></tr></thead>
            <tbody className="divide-y divide-slate-100">
              {topicList.map((t) => (
                <tr key={t.id}>
                  <td className="py-2 pr-4 align-top whitespace-nowrap text-slate-500">{fmtDate(t.week_start)}</td>
                  <td className="py-2 pr-4 align-top"><p className="font-medium text-slate-800">{t.topic}</p><p className="text-xs text-slate-500">{t.angle}</p></td>
                  <td className="py-2 align-top text-right">
                    {t.content_item_id ? <StatusPill status="draft" /> : (
                      <Button variant="secondary" onClick={() => nextPost.mutate(t.id)} disabled={busy}>Write</Button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table></div>
        )}
        <ErrorText error={topics.error || data.error} />
      </Card>
    </>
  );
}

export function LinkedInPage() {
  return <ProjectGrowthLayout>{(project) => <LinkedInBody project={project} />}</ProjectGrowthLayout>;
}

// ---------------------------------------------------------------- Blogs
function BlogCard({ blog, projectId }: { blog: ContentItem; projectId: number }) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(blog.body);
  const [url, setUrl] = useState(blog.published_url);
  const refresh = () => qc.invalidateQueries({ queryKey: ["blogs", projectId] });
  const update = useMutation({ mutationFn: (f: Parameters<typeof updateContent>[1]) => updateContent(blog.id, f), onSuccess: () => { setEditing(false); refresh(); } });
  const remove = useMutation({ mutationFn: () => deleteContent(blog.id), onSuccess: refresh });

  return (
    <Card
      title={<span className="flex flex-wrap items-center gap-2">{blog.title} <StatusPill status={blog.status} /></span>}
      actions={
        <>
          <Button variant="secondary" onClick={() => setOpen(!open)}>{open ? "Hide" : "Read"}</Button>
          <CopyButton text={`# ${blog.title}\n\n${blog.body}`} />
          {blog.status === "draft" ? <Button onClick={() => update.mutate({ status: "approved" })} loading={update.isPending}>Approve</Button> : null}
          <Button variant="danger" onClick={() => confirm("Delete this blog post?") && remove.mutate()}><Trash2 size={14} /></Button>
        </>
      }
    >
      {blog.data.meta_description ? <p className="text-sm text-slate-500">{blog.data.meta_description}</p> : null}
      {blog.status !== "draft" ? (
        <div className="mt-3 flex flex-col gap-2 sm:flex-row sm:items-center">
          <input className={inputClass} placeholder="Paste the published link, e.g. https://yoursite.com/blog/post" value={url} onChange={(e) => setUrl(e.target.value)} />
          <Button onClick={() => update.mutate({ published_url: url })} loading={update.isPending} disabled={!url.trim() || url === blog.published_url}>Save link</Button>
        </div>
      ) : <p className="mt-2 text-xs text-slate-400">Approve it, publish it on your site, then paste the link here so Reddit and X replies can use it.</p>}
      {blog.published_url ? (
        <p className="mt-2 text-sm"><a href={blog.published_url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-emerald-700 hover:underline">{blog.published_url} <ExternalLink size={12} /></a> · available to reply drafts</p>
      ) : null}
      {open ? (
        editing ? (
          <div className="mt-4">
            <textarea className={`${inputClass} font-mono`} rows={20} value={draft} onChange={(e) => setDraft(e.target.value)} />
            <div className="mt-2 flex gap-2">
              <Button onClick={() => update.mutate({ body: draft })} loading={update.isPending}>Save</Button>
              <Button variant="secondary" onClick={() => { setDraft(blog.body); setEditing(false); }}>Cancel</Button>
            </div>
          </div>
        ) : (
          <div className="mt-4">
            <div className="mb-2"><Button variant="secondary" onClick={() => setEditing(true)}>Edit</Button></div>
            <article className="prose prose-slate max-w-none rounded-2xl bg-slate-50 p-5"><ReactMarkdown>{blog.body}</ReactMarkdown></article>
          </div>
        )
      ) : null}
      <ErrorText error={update.error || remove.error} />
    </Card>
  );
}

function BlogsBody({ project }: { project: Project }) {
  const qc = useQueryClient();
  const blogs = useQuery({ queryKey: ["blogs", project.id], queryFn: () => listBlogs(project.id) });
  const [topic, setTopic] = useState("");
  const [keywords, setKeywords] = useState("");
  const create = useMutation({
    mutationFn: () => generateBlog(project.id, topic, keywords),
    onSuccess: () => { setTopic(""); setKeywords(""); qc.invalidateQueries({ queryKey: ["blogs", project.id] }); },
  });
  return (
    <>
      <Card title="Blogs">
        <p className="text-sm text-slate-600">Write a post, approve it, publish it on your site, then save the link. Published blogs are offered to the reply drafts as links (only when they fit).</p>
        <div className="mt-4 grid grid-cols-1 gap-2 sm:grid-cols-[2fr_1fr_auto]">
          <input className={inputClass} placeholder="Topic, e.g. How to choose a CRM for a 10-person agency" value={topic} onChange={(e) => setTopic(e.target.value)} />
          <input className={inputClass} placeholder="Keywords (optional)" value={keywords} onChange={(e) => setKeywords(e.target.value)} />
          <Button onClick={() => create.mutate()} loading={create.isPending} disabled={!topic.trim()}>Write blog</Button>
        </div>
        {create.isPending ? <div className="mt-3"><Note>Writing a 1,200–1,800 word post. This takes 1–2 minutes.</Note></div> : null}
        <ErrorText error={create.error || blogs.error} />
      </Card>
      {(blogs.data?.blogs ?? []).map((b) => <BlogCard key={b.id} blog={b} projectId={project.id} />)}
    </>
  );
}

export function BlogsPage() {
  return <ProjectGrowthLayout>{(project) => <BlogsBody project={project} />}</ProjectGrowthLayout>;
}
