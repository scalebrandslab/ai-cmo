import { apiJson } from "./client";
import type { Project, ProjectSummary, SocialLinks } from "../types";

export function listProjects(): Promise<Project[]> {
  return apiJson<Project[]>("/projects");
}

export function getProject(id: number): Promise<Project> {
  return apiJson<Project>(`/projects/${id}`);
}

export function getProjectSummary(id: number): Promise<ProjectSummary> {
  return apiJson<ProjectSummary>(`/projects/${id}/summary`);
}

export function deleteProject(id: number): Promise<{ ok: boolean }> {
  return apiJson(`/projects/${id}`, { method: "DELETE" });
}

export function pauseProject(id: number): Promise<{ ok: boolean }> {
  return apiJson(`/projects/${id}/pause`, { method: "POST" });
}

export function resumeProject(id: number): Promise<{ ok: boolean }> {
  return apiJson(`/projects/${id}/resume`, { method: "POST" });
}

export function updateSocialLinks(id: number, social_links: SocialLinks): Promise<{ social_links: SocialLinks }> {
  return apiJson(`/projects/${id}/social-links`, {
    method: "PUT",
    body: JSON.stringify({ social_links }),
  });
}

export function discoverSocialLinks(id: number): Promise<{ social_links: SocialLinks; found_new: string[] }> {
  return apiJson(`/projects/${id}/social-links/discover`, { method: "POST" });
}

export interface NextAction {
  domain: string;
  priority: "high" | "medium" | "low";
  icon: string;
  title: string;
  description: string;
}

export function getNextActions(id: number): Promise<{ actions: NextAction[] }> {
  return apiJson<{ actions: NextAction[] }>(`/projects/${id}/next-actions`);
}
