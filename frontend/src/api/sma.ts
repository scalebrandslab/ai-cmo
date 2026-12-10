import { apiFetch, apiJson } from "./client";

export type SmaPlatform = "linkedin" | "x" | "reddit";
export type DataSource = "api" | "public" | "manual" | "ai" | "unavailable";

export interface SmaPost {
  id: string;
  url: string;
  text: string;
  date: string;
  format: string;
  likes: number | null;
  comments: number | null;
  shares: number | null;
  impressions: number | null;
  clicks: number | null;
  engagement: number | null;
  engagement_rate: number | null;
}

export interface CategoryScore {
  score: number | null;
  status: "scored" | "provisional" | "insufficient_data";
  provisional: boolean;
  reasons: string[];
  source: DataSource;
}

export interface OverallScore {
  score: number | null;
  provisional: boolean;
  missing: string[];
  weights_used: Record<string, number>;
  explanation: string;
}

export interface Scores {
  categories: Record<string, CategoryScore>;
  overall: OverallScore;
}

export interface WeeklyRow {
  week: string;
  posts: number;
  engagement: number;
  avg_engagement: number;
  impressions: number | null;
}

export interface PlatformResult {
  platform: SmaPlatform;
  url: string;
  handle: string;
  source: DataSource;
  account: {
    name?: string | null;
    bio?: string | null;
    followers?: number | null;
    following?: number | null;
    total_posts?: number | null;
    impressions?: number | null;
    reach?: number | null;
    profile_visits?: number | null;
    karma?: number | null;
    verified?: boolean | null;
    profile_fetched?: boolean;
  };
  availability: Record<string, DataSource>;
  synced_at: string | null;
  from_cache: boolean;
  errors: string[];
  error_code: string | null;
  warnings: string[];
  content: {
    post_count: number;
    posts_with_metrics: number;
    avg_engagement: number | null;
    median_engagement: number | null;
    avg_engagement_rate: number | null;
    top_posts: SmaPost[];
    bottom_posts: SmaPost[];
    formats: { format: string; count: number; share: number; avg_engagement: number }[];
    best_format: string | null;
    keywords: { term: string; posts: number; avg_engagement: number }[];
  };
  engagement: {
    likes: number | null;
    comments: number | null;
    shares: number | null;
    impressions: number | null;
    total_engagement: number | null;
    avg_engagement_rate: number | null;
    comment_share: number | null;
    weekly: WeeklyRow[];
    trend: "up" | "down" | "flat" | null;
  };
  consistency: {
    total_posts: number | null;
    range_days: number;
    avg_per_week: number;
    recommended_per_week: number;
    frequency_label: string;
    longest_gap_days: number | null;
    gaps: { from: string; to: string; days: number }[];
    regularity: number | null;
    active_weeks: number | null;
    weeks_in_range: number | null;
    by_weekday: Record<string, number>;
    manual?: boolean;
  } | null;
  scores: Scores;
}

export interface CompetitorResult {
  id: number;
  platform: SmaPlatform;
  url: string;
  handle: string;
  label: string;
  source: DataSource;
  errors: string[];
  bio: string;
  synced_at: string | null;
  summary: {
    followers: number | null;
    posts_in_range: number;
    avg_per_week: number;
    avg_engagement: number | null;
    avg_engagement_rate: number | null;
    formats: { format: string; count: number; share: number; avg_engagement: number }[];
    keywords: { term: string; posts: number }[];
    top_posts: SmaPost[];
  } | null;
  ai?: { themes?: string[]; formats?: string; positioning?: string; engagement_note?: string } | null;
}

export interface AiAnalysis {
  topics: { platform: string; topic: string; posts: number; performance: string; evidence: string }[];
  audience_relevance: Record<string, { score: number; rationale: string }>;
  strengths: string[];
  weaknesses: string[];
  content_suggestions: string[];
  engagement_suggestions: string[];
  content_pillars: { name: string; why: string; example_post?: string }[];
  posting_schedule: { platform: string; posts_per_week: number; best_days: string[]; notes?: string }[];
  recommendations: { title: string; detail: string; evidence?: string; impact?: string; assumption?: boolean }[];
  plan_30_days: { week: number; focus: string; actions: string[] }[];
  assumptions: string[];
}

export interface AuditResult {
  version: number;
  range: { days: number; start: string; end: string };
  platforms: Partial<Record<SmaPlatform, PlatformResult>>;
  missing_platforms: SmaPlatform[];
  competitors: CompetitorResult[];
  scores: Scores;
  ai: AiAnalysis | null;
  ai_error: string;
  comparison: {
    previous_audit_id: number;
    previous_date: string;
    previous_score: number | null;
    score_delta: number | null;
    category_deltas: Record<string, number | null>;
    platform_deltas: Record<string, { followers: number | null; avg_engagement: number | null; avg_per_week: number | null }>;
  } | null;
}

export interface AuditRow {
  id: number;
  project_id: number;
  status: "queued" | "running" | "completed" | "failed";
  range_days: number;
  task_id: string | null;
  overall_score: number | null;
  provisional: boolean;
  error: string;
  created_at: string;
  completed_at: string | null;
  result?: AuditResult;
}

export interface Connection {
  state: "connected" | "not_connected" | "not_configured" | "expired" | "public";
  method: string | null;
  detail: string;
  expires_at?: number | null;
  days_left?: number | null;
}

export interface Competitor {
  id: number;
  platform: SmaPlatform;
  url: string;
  handle: string;
  label: string;
}

export interface SmaOverview {
  latest: AuditRow | null;
  running: AuditRow | null;
  last_failed: AuditRow | null;
  history: AuditRow[];
  accounts: Partial<Record<SmaPlatform, string>>;
  unsupported_links: string[];
  competitors: Competitor[];
  connections: Record<SmaPlatform, Connection>;
  limits: { max_competitors: number; range_days: number[] };
}

export const getSmaOverview = (projectId: number) =>
  apiJson<SmaOverview>(`/projects/${projectId}/social-media-audit`);

export const getAudit = (auditId: number) => apiJson<{ audit: AuditRow }>(`/social-media-audit/${auditId}`);

export const runAudit = (projectId: number, rangeDays: number, forceRefresh: boolean) =>
  apiJson<{ audit: AuditRow; task_id: string; already_running?: boolean }>(`/projects/${projectId}/social-media-audit/run`, {
    method: "POST",
    body: JSON.stringify({ range_days: rangeDays, force_refresh: forceRefresh }),
  });

export const addCompetitor = (projectId: number, url: string, label: string) =>
  apiJson<{ competitor: Competitor }>(`/projects/${projectId}/social-media-audit/competitors`, {
    method: "POST",
    body: JSON.stringify({ url, label }),
  });

export const deleteCompetitor = (projectId: number, competitorId: number) =>
  apiJson<{ ok: boolean }>(`/projects/${projectId}/social-media-audit/competitors/${competitorId}`, { method: "DELETE" });

export const saveManualNumbers = (projectId: number, platform: SmaPlatform, metrics: Record<string, unknown>) =>
  apiJson<{ snapshot: unknown }>(`/projects/${projectId}/social-media-audit/manual`, {
    method: "POST",
    body: JSON.stringify({ platform, metrics }),
  });

export const linkedinConnectUrl = (projectId: number) =>
  apiJson<{ url: string }>(`/linkedin/connect?project_id=${projectId}`);

export const linkedinDisconnect = () => apiJson<{ ok: boolean }>(`/linkedin/disconnect`, { method: "POST" });

export async function exportAudit(auditId: number, format: "pdf" | "md" | "json"): Promise<void> {
  const resp = await apiFetch(`/social-media-audit/${auditId}/export?format=${format}`);
  if (!resp.ok) {
    const body = await resp.json().catch(() => ({}));
    throw new Error(body.error ?? "Export failed");
  }
  const disposition = resp.headers.get("Content-Disposition") ?? "";
  const name = /filename="([^"]+)"/.exec(disposition)?.[1] ?? `social-media-audit-${auditId}.${format}`;
  const url = URL.createObjectURL(await resp.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}
