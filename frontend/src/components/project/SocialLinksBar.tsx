import { useState } from "react";
import { ExternalLink, Loader2, Pencil, Search } from "lucide-react";
import { SOCIAL_PLATFORMS, type Project, type SocialLinks } from "../../types";
import { useI18n } from "../../i18n";
import { useDiscoverSocialLinks, useUpdateSocialLinks } from "../../hooks/useProject";
import { SocialLinksFields, cleanSocialLinks } from "../social/SocialLinksFields";

/** Shows a project's social accounts with Edit and "Find on website" actions. */
export function SocialLinksBar({ project }: { project: Project }) {
  const { t } = useI18n();
  const links = project.social_links ?? {};
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<SocialLinks>(links);
  const [message, setMessage] = useState<string | null>(null);
  const update = useUpdateSocialLinks();
  const discover = useDiscoverSocialLinks();

  const saved = SOCIAL_PLATFORMS.filter((p) => links[p]);
  const buttonClass =
    "inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-600 transition-colors hover:border-slate-300 hover:text-slate-900 disabled:opacity-50";

  const handleSave = async () => {
    await update.mutateAsync({ id: project.id, links: cleanSocialLinks(draft) });
    setEditing(false);
    setMessage(null);
  };

  const handleDiscover = async () => {
    const result = await discover.mutateAsync(project.id);
    setMessage(
      result.found_new.length > 0
        ? t("social.foundNew", { count: result.found_new.length })
        : t("social.foundNone"),
    );
  };

  if (editing) {
    return (
      <div className="mt-4 w-full rounded-2xl border border-slate-200 bg-slate-50/60 p-4 md:w-[40rem]">
        <SocialLinksFields value={draft} onChange={setDraft} />
        <div className="mt-3 flex gap-2">
          <button
            onClick={handleSave}
            disabled={update.isPending}
            className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
          >
            {t("social.save")}
          </button>
          <button onClick={() => setEditing(false)} className={buttonClass}>
            {t("social.cancel")}
          </button>
        </div>
        {update.error ? <p className="mt-2 text-xs text-red-600">{update.error.message}</p> : null}
      </div>
    );
  }

  return (
    <div className="mt-3 flex flex-wrap items-center gap-2">
      {saved.length === 0 ? (
        <span className="text-sm text-slate-400">{t("social.none")}</span>
      ) : (
        saved.map((platform) => (
          <a
            key={platform}
            href={links[platform]}
            target="_blank"
            rel="noopener noreferrer"
            title={links[platform]}
            className="inline-flex items-center gap-1.5 rounded-full bg-slate-100 px-3 py-1 text-xs font-semibold text-slate-700 transition-colors hover:bg-slate-200"
          >
            {t(`social.${platform}`)} <ExternalLink size={12} />
          </a>
        ))
      )}
      <button
        onClick={() => {
          setDraft(links);
          setEditing(true);
        }}
        className={buttonClass}
      >
        <Pencil size={12} /> {t("social.edit")}
      </button>
      <button onClick={handleDiscover} disabled={discover.isPending} className={buttonClass}>
        {discover.isPending ? <Loader2 size={12} className="animate-spin" /> : <Search size={12} />}
        {discover.isPending ? t("social.discovering") : t("social.discover")}
      </button>
      {message ? <span className="text-xs text-slate-500">{message}</span> : null}
    </div>
  );
}
