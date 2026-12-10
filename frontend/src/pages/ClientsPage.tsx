import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, ExternalLink, Trash2 } from "lucide-react";
import { useI18n } from "../i18n";
import { normalizeUrl, urlInputProps } from "../utils/url";
import { createClient, deleteClient, listClients, runIcpAudit, updateClientLinks, type Client } from "../api/growth";
import { SocialLinksFields, cleanSocialLinks } from "../components/social/SocialLinksFields";
import { SocialAuditPanel } from "../components/growth/SocialAuditPanel";
import { BulletList, Button, Card, ErrorText, Note, ScoreBadge, inputClass } from "../components/growth/ui";
import { SOCIAL_PLATFORMS, type SocialLinks } from "../types";

function IcpReportView({ client }: { client: Client }) {
  const r = client.icp_report;
  if (!r?.summary) return <p className="text-sm text-slate-400">No ICP report yet.</p>;
  const fit = r.content_fit ?? {};
  return (
    <div className="space-y-5">
      <Note tone="slate">{r.summary}</Note>
      <div>
        <h3 className="mb-2 text-sm font-semibold text-slate-900">Who they should target</h3>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {(r.segments ?? []).map((s, i) => (
            <div key={i} className="rounded-2xl border border-slate-200 p-4">
              <p className="font-semibold text-slate-900">{s.name} {s.priority ? <span className="text-xs font-normal text-slate-400">· {s.priority}</span> : null}</p>
              <p className="mt-1 text-sm text-slate-600">{s.who}</p>
              {s.buying_triggers?.length ? <p className="mt-2 text-xs text-slate-500">Buying triggers: {s.buying_triggers.join(", ")}</p> : null}
            </div>
          ))}
        </div>
      </div>
      <div className="grid grid-cols-1 gap-6 md:grid-cols-3">
        <div><h3 className="mb-2 text-sm font-semibold text-slate-900">Their problems</h3><BulletList items={r.pains} /></div>
        <div><h3 className="mb-2 text-sm font-semibold text-slate-900">Their goals</h3><BulletList items={r.goals} /></div>
        <div><h3 className="mb-2 text-sm font-semibold text-slate-900">Objections</h3><BulletList items={r.objections} /></div>
      </div>
      <div>
        <h3 className="mb-2 text-sm font-semibold text-slate-900">Where they hang out</h3>
        <ul className="space-y-2 text-sm text-slate-700">
          {(r.where_they_hang_out ?? []).map((w, i) => (
            <li key={i}><span className="font-semibold">{w.channel}</span>: {w.specifics} <span className="text-slate-500">({w.why})</span></li>
          ))}
        </ul>
      </div>
      <div><h3 className="mb-2 text-sm font-semibold text-slate-900">Messaging angles</h3><BulletList items={r.messaging_angles} /></div>
      <div className="rounded-2xl border border-slate-200 p-4">
        <div className="flex items-center gap-3"><h3 className="text-sm font-semibold text-slate-900">Does their current content fit this customer?</h3><ScoreBadge score={fit.score} /></div>
        {fit.verdict ? <p className="mt-2 text-sm text-slate-700">{fit.verdict}</p> : null}
        <div className="mt-3 grid grid-cols-1 gap-6 md:grid-cols-3">
          <div><p className="mb-1 text-xs font-semibold uppercase text-slate-400">Working</p><BulletList items={fit.working} /></div>
          <div><p className="mb-1 text-xs font-semibold uppercase text-slate-400">Gaps</p><BulletList items={fit.gaps} /></div>
          <div>
            <p className="mb-1 text-xs font-semibold uppercase text-slate-400">Recommendations</p>
            <ol className="list-decimal space-y-1 pl-5 text-sm text-slate-700">
              {(fit.recommendations ?? []).map((x, i) => <li key={i}><span className="font-semibold">{x.title}</span> — {x.detail}</li>)}
            </ol>
          </div>
        </div>
      </div>
      {r.inputs ? (
        <p className="text-xs text-slate-400">
          Based on: website {r.inputs.website_fetched ? "✓" : "(couldn't fetch)"}{r.inputs.social.length ? ` · ${r.inputs.social.length} social account(s)` : ""}{r.inputs.content_notes ? " · your notes" : ""}
        </p>
      ) : null}
    </div>
  );
}

function ClientDetail({ client }: { client: Client }) {
  const { t } = useI18n();
  const qc = useQueryClient();
  const refresh = () => qc.invalidateQueries({ queryKey: ["clients"] });
  const [notes, setNotes] = useState(client.icp_report?.inputs?.content_notes ?? "");
  const [editingLinks, setEditingLinks] = useState(false);
  const [links, setLinks] = useState<SocialLinks>(client.social_links);
  const audit = useMutation({ mutationFn: () => runIcpAudit(client.id, notes), onSuccess: refresh });
  const saveLinks = useMutation({ mutationFn: () => updateClientLinks(client.id, cleanSocialLinks(links)), onSuccess: () => { setEditingLinks(false); refresh(); } });
  const remove = useMutation({ mutationFn: () => deleteClient(client.id), onSuccess: refresh });
  const saved = SOCIAL_PLATFORMS.filter((p) => client.social_links[p]);

  return (
    <div className="space-y-4">
      <Card
        title={client.name}
        actions={<Button variant="danger" onClick={() => confirm(`Delete ${client.name}?`) && remove.mutate()}><Trash2 size={14} /> Delete</Button>}
      >
        <a href={client.url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800">{client.url} <ExternalLink size={12} /></a>
        {editingLinks ? (
          <div className="mt-3">
            <SocialLinksFields value={links} onChange={setLinks} />
            <div className="mt-2 flex gap-2">
              <Button onClick={() => saveLinks.mutate()} loading={saveLinks.isPending}>Save</Button>
              <Button variant="secondary" onClick={() => setEditingLinks(false)}>Cancel</Button>
            </div>
          </div>
        ) : (
          <div className="mt-3 flex flex-wrap items-center gap-2">
            {saved.length ? saved.map((p) => (
              <a key={p} href={client.social_links[p]} target="_blank" rel="noopener noreferrer" className="rounded-full bg-slate-100 px-3 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-200">{t(`social.${p}`)}</a>
            )) : <span className="text-sm text-slate-400">No social links</span>}
            <Button variant="secondary" onClick={() => { setLinks(client.social_links); setEditingLinks(true); }}>Edit links</Button>
          </div>
        )}
      </Card>

      <Card title="ICP audit" actions={<Button onClick={() => audit.mutate()} loading={audit.isPending}>{client.icp_report?.summary ? "Re-run ICP audit" : "Run ICP audit"}</Button>}>
        <label className="mb-4 flex flex-col gap-1 text-xs font-medium text-slate-500">
          Optional: paste a few recent posts or describe their current content (helps when LinkedIn/Instagram can't be read automatically)
          <textarea className={inputClass} rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} />
        </label>
        {audit.isPending ? <div className="mb-4"><Note>Reading the website and social accounts, then building the report. About a minute.</Note></div> : null}
        <ErrorText error={audit.error || saveLinks.error || remove.error} />
        <IcpReportView client={client} />
      </Card>

      {saved.length ? <SocialAuditPanel kind="clients" ownerId={client.id} links={client.social_links} /> : null}
    </div>
  );
}

export function ClientsPage() {
  const qc = useQueryClient();
  const clients = useQuery({ queryKey: ["clients"], queryFn: listClients });
  const [selected, setSelected] = useState<number | null>(null);
  const [url, setUrl] = useState("");
  const [name, setName] = useState("");
  const [links, setLinks] = useState<SocialLinks>({});
  const create = useMutation({
    mutationFn: () => createClient({ url: normalizeUrl(url), name, social_links: cleanSocialLinks(links) }),
    onSuccess: ({ client }) => { setUrl(""); setName(""); setLinks({}); setSelected(client.id); qc.invalidateQueries({ queryKey: ["clients"] }); },
  });
  const list = clients.data?.clients ?? [];
  const current = list.find((c) => c.id === selected) ?? list[0];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-4xl font-bold tracking-tight text-slate-900">Clients</h1>
        <p className="mt-1.5 text-[15px] text-slate-500">Add a client's website and social links to get an Ideal Customer Profile audit.</p>
      </div>
      <Card title="Add a client">
        <form
          onSubmit={(e) => { e.preventDefault(); if (url.trim() && !create.isPending) create.mutate(); }}
        >
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-[2fr_1fr_auto]">
            <input className={inputClass} {...urlInputProps} aria-label="Client website" placeholder="client-website.com" value={url} onChange={(e) => setUrl(e.target.value)} />
            <input className={inputClass} aria-label="Client name" placeholder="Name (optional)" value={name} onChange={(e) => setName(e.target.value)} />
            <Button type="submit" loading={create.isPending} disabled={!url.trim()}>Add client</Button>
          </div>
          <details className="group mt-3">
            <summary className="inline-flex cursor-pointer list-none items-center gap-1 text-xs font-medium text-slate-500 hover:text-slate-800 [&::-webkit-details-marker]:hidden">
              <ChevronDown size={14} className="transition-transform group-open:rotate-180" />
              Add social links (optional; we also look for them on the website)
            </summary>
            <div className="mt-3"><SocialLinksFields value={links} onChange={setLinks} /></div>
          </details>
        </form>
        <ErrorText error={create.error || clients.error} />
      </Card>

      {list.length ? (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-[220px_minmax(0,1fr)]">
          <nav className="space-y-1">
            {list.map((c) => (
              <button key={c.id} onClick={() => setSelected(c.id)}
                className={`w-full rounded-xl px-3 py-2 text-left text-sm font-medium ${current?.id === c.id ? "bg-slate-900 text-white" : "text-slate-700 hover:bg-slate-100"}`}>
                {c.name}
                {c.icp_report?.content_fit?.score != null ? <span className="ml-2 text-xs opacity-70">{c.icp_report.content_fit.score}/100</span> : null}
              </button>
            ))}
          </nav>
          {current ? <ClientDetail key={current.id} client={current} /> : null}
        </div>
      ) : clients.isLoading ? null : (
        <Note>No clients yet. Add a client's website above to run their ICP audit.</Note>
      )}
    </div>
  );
}
