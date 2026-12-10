import { SOCIAL_PLATFORMS, type SocialLinks } from "../../types";
import { useI18n } from "../../i18n";
import { normalizeUrl, urlInputProps } from "../../utils/url";

const PLACEHOLDERS: Record<(typeof SOCIAL_PLATFORMS)[number], string> = {
  linkedin: "https://www.linkedin.com/company/your-company",
  x: "https://x.com/yourhandle",
  reddit: "https://www.reddit.com/r/yoursubreddit",
  instagram: "https://www.instagram.com/yourhandle",
  youtube: "https://www.youtube.com/@yourchannel",
};

/** Five URL inputs, one per social platform. Used by the add-company forms and the edit view. */
export function SocialLinksFields({
  value,
  onChange,
  dark = false,
}: {
  value: SocialLinks;
  onChange: (next: SocialLinks) => void;
  dark?: boolean;
}) {
  const { t } = useI18n();
  const inputClass = dark
    ? "w-full rounded-xl border border-white/10 bg-white/5 px-3 py-2 text-sm text-white placeholder:text-white/30 focus:border-brand-500 focus:outline-none"
    : "w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm placeholder:text-slate-400 focus:border-brand-500 focus:outline-none";
  const labelClass = dark ? "text-xs font-medium text-white/60" : "text-xs font-medium text-slate-500";

  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
      {SOCIAL_PLATFORMS.map((platform) => (
        <label key={platform} className="flex flex-col gap-1 text-left">
          <span className={labelClass}>{t(`social.${platform}`)}</span>
          <input
            {...urlInputProps}
            value={value[platform] ?? ""}
            onChange={(e) => onChange({ ...value, [platform]: e.target.value })}
            placeholder={PLACEHOLDERS[platform]}
            className={inputClass}
          />
        </label>
      ))}
    </div>
  );
}

/** Drop blank entries before sending to the API, and add https:// to links typed without it (e.g. "x.com/brand"). */
export function cleanSocialLinks(links: SocialLinks): SocialLinks {
  return Object.fromEntries(
    Object.entries(links)
      .filter(([, v]) => typeof v === "string" && v.trim())
      .map(([k, v]) => {
        const link = v!.trim();
        return [k, link.includes(".") ? normalizeUrl(link) : link];
      }),
  ) as SocialLinks;
}
