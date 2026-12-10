import { apiJson } from "./client";
import type { ApprovalRecord as Approval } from "../types";

export interface XStatus {
  state: "connected" | "not_connected" | "not_configured" | "expired";
  username: string | null;
  scopes: string | null;
  redirect_uri: string;
}

export const getXStatus = () => apiJson<XStatus>("/x/status");

export const xConnectUrl = (projectId: number) => apiJson<{ url: string }>(`/x/connect?project_id=${projectId}`);

export const xDisconnect = () => apiJson<{ ok: boolean }>("/x/disconnect", { method: "POST" });

export const listXPosts = (projectId: number) => apiJson<{ posts: Approval[] }>(`/projects/${projectId}/x/posts`);

export const queueXPost = (projectId: number, text: string) =>
  apiJson<{ approval: Approval }>(`/projects/${projectId}/x/posts`, { method: "POST", body: JSON.stringify({ text }) });

export const draftXPosts = (projectId: number, topic: string) =>
  apiJson<{ posts: string[] }>(`/projects/${projectId}/x/draft`, { method: "POST", body: JSON.stringify({ topic }) });
