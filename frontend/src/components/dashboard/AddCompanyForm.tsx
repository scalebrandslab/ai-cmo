import { useState } from "react";
import { ChevronDown, ChevronUp, Loader2, Plus } from "lucide-react";
import { useI18n } from "../../i18n";
import { useCreateMonitor } from "../../hooks/useMonitors";
import type { SocialLinks } from "../../types";
import { SocialLinksFields, cleanSocialLinks } from "../social/SocialLinksFields";
import { normalizeUrl, urlInputProps } from "../../utils/url";

/** Compact "add another company" form shown on the dashboard once projects exist. */
export function AddCompanyForm({ onCreated }: { onCreated: (taskId: string, url: string) => void }) {
  const { t, locale } = useI18n();
  const createMonitor = useCreateMonitor();
  const [url, setUrl] = useState("");
  const [showSocial, setShowSocial] = useState(false);
  const [social, setSocial] = useState<SocialLinks>({});

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const site = normalizeUrl(url);
    if (!site) return;
    const result = await createMonitor.mutateAsync({
      url: site,
      cron_expr: "0 9 * * *",
      locale,
      social_links: cleanSocialLinks(social),
    });
    setUrl("");
    setSocial({});
    setShowSocial(false);
    if (result.task_id) onCreated(result.task_id, site);
  };

  return (
    <form onSubmit={handleSubmit} className="mb-8 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
      <p className="mb-3 text-sm font-semibold text-slate-700">{t("social.addCompanyTitle")}</p>
      <div className="flex flex-col gap-2 sm:flex-row">
        <input
          {...urlInputProps}
          required
          aria-label={t("social.addCompanyTitle")}
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          placeholder={t("monitorForm.urlPlaceholder")}
          className="flex-1 rounded-xl border border-slate-200 px-4 py-2.5 text-sm placeholder:text-slate-400 focus:border-brand-500 focus:outline-none"
        />
        <button
          type="submit"
          disabled={createMonitor.isPending || !url.trim()}
          className="inline-flex items-center justify-center gap-2 rounded-xl bg-brand-500 px-4 py-2.5 text-sm font-semibold text-white hover:bg-brand-600 disabled:opacity-50"
        >
          {createMonitor.isPending ? <Loader2 size={16} className="animate-spin" /> : <Plus size={16} />}
          {t("social.addCompany")}
        </button>
      </div>
      <button
        type="button"
        onClick={() => setShowSocial((v) => !v)}
        className="mt-3 inline-flex items-center gap-1 text-xs font-medium text-slate-500 hover:text-slate-800"
      >
        {showSocial ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
        {t(showSocial ? "social.hideLinks" : "social.addLinks")}
      </button>
      {showSocial ? (
        <div className="mt-3">
          <SocialLinksFields value={social} onChange={setSocial} />
          <p className="mt-2 text-xs text-slate-400">{t("social.autoHint")}</p>
        </div>
      ) : null}
      {createMonitor.error ? <p className="mt-2 text-xs text-red-600">{createMonitor.error.message}</p> : null}
    </form>
  );
}
