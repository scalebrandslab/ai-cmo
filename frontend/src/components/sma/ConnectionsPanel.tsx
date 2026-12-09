import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Link2, PencilLine, PlugZap, XCircle } from "lucide-react";
import {
  linkedinConnectUrl, linkedinDisconnect, saveManualNumbers,
  type Connection, type SmaOverview, type SmaPlatform,
} from "../../api/sma";
import { Button, Card, ErrorText, inputClass } from "../growth/ui";
import { PLATFORM_META, SectionTitle } from "./parts";

const STATE_STYLE: Record<Connection["state"], { label: string; cls: string; ok: boolean }> = {
  connected: { label: "Connected", cls: "text-emerald-700", ok: true },
  public: { label: "Public access", cls: "text-sky-700", ok: true },
  not_connected: { label: "Not connected", cls: "text-slate-500", ok: false },
  not_configured: { label: "Not set up", cls: "text-slate-500", ok: false },
  expired: { label: "Expired", cls: "text-red-700", ok: false },
};

function ManualForm({ projectId, platform, onDone }: { projectId: number; platform: SmaPlatform; onDone: () => void }) {
  const qc = useQueryClient();
  const [f, setF] = useState({ followers: "", posts_per_week: "", posts_last_30d: "", avg_engagement: "", impressions: "", profile_visits: "" });
  const save = useMutation({
    mutationFn: () => saveManualNumbers(projectId, platform, f),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["sma", projectId] }); onDone(); },
  });
  const field = (key: keyof typeof f, label: string) => (
    <label className="flex flex-col gap-1 text-xs font-medium text-slate-500">
      {label}
      <input className={inputClass} inputMode="decimal" value={f[key]} onChange={(e) => setF({ ...f, [key]: e.target.value })} />
    </label>
  );
  return (
    <div className="mt-3 rounded-2xl border border-slate-200 bg-slate-50/60 p-4">
      <p className="mb-3 text-sm font-semibold text-slate-700">Enter {PLATFORM_META[platform].name} numbers from the account's own analytics</p>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3">
        {field("followers", "Followers")}
        {field("posts_per_week", "Posts per week")}
        {field("posts_last_30d", "Posts in last 30 days")}
        {field("avg_engagement", "Avg likes + comments per post")}
        {field("impressions", "Impressions (30 days)")}
        {field("profile_visits", "Profile visits (30 days)")}
      </div>
      <p className="mt-2 text-xs text-slate-400">These are labelled "Manual" in the audit and used only when the API can't provide data. Re-run the audit after saving.</p>
      <div className="mt-3 flex gap-2">
        <Button onClick={() => save.mutate()} loading={save.isPending}>Save numbers</Button>
        <Button variant="secondary" onClick={onDone}>Cancel</Button>
      </div>
      <ErrorText error={save.error} />
    </div>
  );
}

export function ConnectionsPanel({ projectId, overview }: { projectId: number; overview: SmaOverview }) {
  const qc = useQueryClient();
  const [manualFor, setManualFor] = useState<SmaPlatform | null>(null);
  const connect = useMutation({
    mutationFn: () => linkedinConnectUrl(projectId),
    onSuccess: ({ url }) => { window.location.href = url; },
  });
  const disconnect = useMutation({
    mutationFn: linkedinDisconnect,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["sma", projectId] }),
  });
  const platforms: SmaPlatform[] = ["linkedin", "x", "reddit"];

  return (
    <Card>
      <SectionTitle right={<span className="text-xs text-slate-400">API keys live in Settings (gear icon, bottom-left)</span>}>Connected accounts</SectionTitle>
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-3">
        {platforms.map((p) => {
          const conn = overview.connections[p];
          const style = STATE_STYLE[conn.state];
          const link = overview.accounts[p];
          return (
            <div key={p} className="flex min-w-0 flex-col rounded-2xl border border-slate-200 p-4">
              <div className="flex items-center justify-between gap-2">
                <p className="flex items-center gap-2 font-semibold text-slate-900">
                  <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ backgroundColor: PLATFORM_META[p].color }} aria-hidden />
                  {PLATFORM_META[p].name}
                </p>
                <span className={`inline-flex items-center gap-1 text-xs font-semibold ${style.cls}`}>
                  {style.ok ? <CheckCircle2 size={14} /> : <XCircle size={14} />}{style.label}
                </span>
              </div>
              <p className="mt-1 truncate text-xs text-slate-400" title={link}>
                {link ? <><Link2 size={11} className="mr-1 inline" />{link}</> : "No link on this project (add it via Edit links in the header)"}
              </p>
              <p className="mt-2 flex-1 text-sm text-slate-600">{conn.detail}</p>
              {conn.method ? <p className="mt-1 text-xs text-slate-400">Method: {conn.method}</p> : null}
              <div className="mt-3 flex flex-wrap gap-2">
                {p === "linkedin" && conn.state !== "connected" ? (
                  <Button onClick={() => connect.mutate()} loading={connect.isPending} disabled={conn.state === "not_configured"}>
                    <PlugZap size={14} /> {conn.state === "expired" ? "Reconnect LinkedIn" : "Connect LinkedIn"}
                  </Button>
                ) : null}
                {p === "linkedin" && conn.state === "connected" ? (
                  <Button variant="secondary" onClick={() => disconnect.mutate()} loading={disconnect.isPending}>Disconnect</Button>
                ) : null}
                {link ? (
                  <Button variant="secondary" onClick={() => setManualFor(manualFor === p ? null : p)}>
                    <PencilLine size={14} /> Enter numbers manually
                  </Button>
                ) : null}
              </div>
            </div>
          );
        })}
      </div>
      <ErrorText error={connect.error || disconnect.error} />
      {manualFor ? <ManualForm projectId={projectId} platform={manualFor} onDone={() => setManualFor(null)} /> : null}
    </Card>
  );
}
