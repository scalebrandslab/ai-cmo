import { apiFetch, apiJson } from "./client";
import type { SocialLinks, SocialPlatform } from "../types";

// ---------- Social audit ----------
export interface TopPost {
  title: string;
  url?: string;
  likes?: number | null;
  comments?: number | null;
  views?: number | null;
  date?: string;
}

export interface SocialMetrics {
  followers?: number | null;
  posts_last_30d?: number | null;
  posts_per_week?: number | null;
  avg_engagement?: number | null;
  engagement_rate?: number | null;
  top_posts?: TopPost[];
  notes?: string;
}

export interface SocialAudit {
  id: number;
  platform: SocialPlatform;
  url: string;
  source: "auto" | "manual" | "needs_manual";
  metrics: SocialMetrics;
  report: {
    score?: number;
    summary?: string;
    problems?: string[];
    fixes?: { title: string; detail: string }[];
  };
  error: string;
  created_at: string;
}

export type AuditOwner = "projects" | "clients";

export const getSocialAudit = (kind: AuditOwner, id: number) =>
  apiJson<{ audits: SocialAudit[] }>(`/${kind}/${id}/social-audit`);

export const runSocialAudit = (kind: AuditOwner, id: number) =>
  apiJson<{ audits: SocialAudit[] }>(`/${kind}/${id}/social-audit/run`, { method: "POST" });

export const saveManualAudit = (kind: AuditOwner, id: number, platform: SocialPlatform, metrics: Record<string, unknown>) =>
  apiJson<{ audit: SocialAudit }>(`/${kind}/${id}/social-audit/manual`, {
    method: "POST",
    body: JSON.stringify({ platform, metrics }),
  });

// ---------- Replies ----------
export interface ReplyApproval {
  id: number;
  approval_type: "reddit_reply" | "twitter_reply";
  status: string;
  title: string;
  target_label: string;
  target_url: string;
  content: string;
  created_at: string;
}

export interface FindRepliesResult {
  queries: string[];
  found: number;
  drafted: { approval_id: number; platform: string; post_url: string; post_title: string; mentions_product: boolean }[];
  skipped: number;
  x_enabled: boolean;
  notes: string[];
}

export const listReplies = (projectId: number) =>
  apiJson<{ replies: ReplyApproval[] }>(`/projects/${projectId}/replies`);

export const findReplies = (projectId: number, limit = 8) =>
  apiJson<FindRepliesResult>(`/projects/${projectId}/replies/find`, {
    method: "POST",
    body: JSON.stringify({ limit }),
  });

// ---------- Content (LinkedIn posts + blogs) ----------
export interface Slide {
  kind: "cover" | "body" | "cta";
  kicker?: string;
  title: string;
  body?: string;
}

export interface ContentItem {
  id: number;
  project_id: number;
  kind: "blog" | "linkedin";
  title: string;
  body: string;
  status: "draft" | "approved" | "published";
  published_url: string;
  created_at: string;
  data: {
    slides?: Slide[];
    alt_hooks?: string[];
    claims_to_verify?: string[];
    suggested_time?: string;
    week_start?: string;
    meta_description?: string;
    slug?: string;
    keywords?: string[];
  };
}

export interface LinkedInTopic {
  id: number;
  week_start: string;
  topic: string;
  angle: string;
  content_item_id: number | null;
}

export const getLinkedIn = (projectId: number) =>
  apiJson<{ topics: LinkedInTopic[]; posts: ContentItem[] }>(`/projects/${projectId}/linkedin`);

export const generateTopics = (projectId: number, weeks = 8) =>
  apiJson<{ topics: LinkedInTopic[] }>(`/projects/${projectId}/linkedin/topics`, {
    method: "POST",
    body: JSON.stringify({ weeks }),
  });

export const generateLinkedInPost = (projectId: number, opts: { topic_id?: number; topic?: string } = {}) =>
  apiJson<{ post: ContentItem }>(`/projects/${projectId}/linkedin/generate`, {
    method: "POST",
    body: JSON.stringify(opts),
  });

export async function downloadCarousel(item: ContentItem): Promise<void> {
  const resp = await apiFetch(`/content/${item.id}/carousel.pdf`);
  if (!resp.ok) {
    const body = await resp.json().catch(() => ({}));
    throw new Error(body.error ?? "Couldn't create the PDF");
  }
  const url = URL.createObjectURL(await resp.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = `carousel-${item.id}.pdf`;
  a.click();
  URL.revokeObjectURL(url);
}

export const listBlogs = (projectId: number) => apiJson<{ blogs: ContentItem[] }>(`/projects/${projectId}/blogs`);

export const generateBlog = (projectId: number, topic: string, keywords: string) =>
  apiJson<{ blog: ContentItem }>(`/projects/${projectId}/blogs`, {
    method: "POST",
    body: JSON.stringify({ topic, keywords }),
  });

export const updateContent = (
  id: number,
  fields: Partial<Pick<ContentItem, "title" | "body" | "status" | "published_url">>,
) =>
  apiJson<{ item: ContentItem }>(`/content/${id}`, { method: "PATCH", body: JSON.stringify(fields) });

export const deleteContent = (id: number) => apiJson<{ ok: boolean }>(`/content/${id}`, { method: "DELETE" });

// ---------- Clients + ICP ----------
export interface IcpReport {
  summary?: string;
  segments?: { name: string; who: string; buying_triggers?: string[]; priority?: string }[];
  pains?: string[];
  goals?: string[];
  objections?: string[];
  where_they_hang_out?: { channel: string; specifics: string; why: string }[];
  messaging_angles?: string[];
  content_fit?: {
    score?: number;
    verdict?: string;
    working?: string[];
    gaps?: string[];
    recommendations?: { title: string; detail: string }[];
  };
  generated_at?: number;
  inputs?: { website_fetched: boolean; social: string[]; content_notes: string };
}

export interface Client {
  id: number;
  name: string;
  url: string;
  social_links: SocialLinks;
  icp_report: IcpReport;
  created_at: string;
}

export const listClients = () => apiJson<{ clients: Client[] }>("/clients");

export const createClient = (data: { name?: string; url: string; social_links: SocialLinks }) =>
  apiJson<{ client: Client }>("/clients", { method: "POST", body: JSON.stringify(data) });

export const updateClientLinks = (id: number, social_links: SocialLinks) =>
  apiJson<{ client: Client }>(`/clients/${id}/social-links`, {
    method: "PUT",
    body: JSON.stringify({ social_links }),
  });

export const deleteClient = (id: number) => apiJson<{ ok: boolean }>(`/clients/${id}`, { method: "DELETE" });

export const runIcpAudit = (id: number, content_notes: string) =>
  apiJson<{ client: Client }>(`/clients/${id}/icp-audit`, {
    method: "POST",
    body: JSON.stringify({ content_notes }),
  });
