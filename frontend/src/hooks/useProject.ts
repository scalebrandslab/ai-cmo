import { useQuery } from "@tanstack/react-query";
import {
  discoverSocialLinks,
  getProject,
  getProjectSummary,
  getNextActions,
  pauseProject,
  resumeProject,
  updateSocialLinks,
} from "../api/projects";
import type { NextAction } from "../api/projects";
import type { ProjectSummary, SocialLinks } from "../types";

export function useProject(id: number) {
  return useQuery({
    queryKey: ["project", id],
    queryFn: () => getProject(id),
  });
}

export function useProjectSummary(id: number) {
  return useQuery<ProjectSummary>({
    queryKey: ["project-summary", id],
    queryFn: () => getProjectSummary(id),
  });
}

export function useNextActions(id: number, enabled = true) {
  return useQuery<{ actions: NextAction[] }>({
    queryKey: ["next-actions", id],
    queryFn: () => getNextActions(id),
    enabled,
    refetchInterval: 60_000,
  });
}

import { useMutation, useQueryClient } from "@tanstack/react-query";

export function useSetProjectPause() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, pause }: { id: number; pause: boolean }) =>
      pause ? pauseProject(id) : resumeProject(id),
    onSuccess: (_, { id }) => {
      qc.invalidateQueries({ queryKey: ["project-summary", id] });
    },
  });
}

function useInvalidateProject() {
  const qc = useQueryClient();
  return (id: number) => {
    qc.invalidateQueries({ queryKey: ["project-summary", id] });
    qc.invalidateQueries({ queryKey: ["project", id] });
    qc.invalidateQueries({ queryKey: ["projects"] });
  };
}

export function useUpdateSocialLinks() {
  const invalidate = useInvalidateProject();
  return useMutation({
    mutationFn: ({ id, links }: { id: number; links: SocialLinks }) => updateSocialLinks(id, links),
    onSuccess: (_, { id }) => invalidate(id),
  });
}

export function useDiscoverSocialLinks() {
  const invalidate = useInvalidateProject();
  return useMutation({
    mutationFn: (id: number) => discoverSocialLinks(id),
    onSuccess: (_, id) => invalidate(id),
  });
}
