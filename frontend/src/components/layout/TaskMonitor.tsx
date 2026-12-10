import { useAllTasks } from "../../hooks/useTasks";
import { useProjects } from "../../hooks/useProjects";
import { Loader2, Activity, Minus } from "lucide-react";
import { motion, AnimatePresence } from "framer-motion";
import { useState } from "react";
import { AnalysisDialog } from "../monitors/AnalysisDialog";
import type { TaskRecord } from "../../types";

const MINIMIZED_KEY = "aicmo.taskMonitorMinimized";

/** Plain-language label for each pipeline stage, so the toast never shows raw model output. */
const STAGE_LABELS: Record<string, string> = {
  context_build: "Reading the website",
  signal_collect: "Collecting signals",
  signal_normalize: "Organizing results",
  domain_review: "Reviewing channels",
  finding_verification: "Checking findings",
  strategy_synthesis: "Writing next steps",
  persist_publish: "Saving results",
  autopilot: "Drafting content",
  reporting: "Writing the report",
};

/** Plain-language status: the stage name when known, never raw log lines, JSON or model output. */
function friendlyStatus(task: TaskRecord): string {
  const last = task.progress?.[task.progress.length - 1];
  if (last?.stage && STAGE_LABELS[last.stage]) return `${STAGE_LABELS[last.stage]}…`;
  return task.task_kind === "report" ? "Writing the report…" : "Analyzing the website…";
}

export function GlobalTaskMonitor() {
  const { data: tasks } = useAllTasks();
  const { data: projects } = useProjects();
  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(null);
  const [minimized, setMinimizedState] = useState(() => {
    try { return sessionStorage.getItem(MINIMIZED_KEY) === "1"; } catch { return false; }
  });
  const setMinimized = (value: boolean) => {
    setMinimizedState(value);
    try { sessionStorage.setItem(MINIMIZED_KEY, value ? "1" : "0"); } catch { /* storage unavailable */ }
  };

  const runningTasks = (tasks ?? []).filter(
    (t) => t.status === "running" || t.status === "pending"
  );

  if (runningTasks.length === 0) return null;

  const projectUrl = (projectId: number) => projects?.find((p) => p.id === projectId)?.url ?? "";
  const selected = runningTasks.find((t) => t.task_id === selectedTaskId);

  return (
    <>
      <div className="fixed bottom-4 right-4 z-40 flex flex-col items-end gap-3 sm:bottom-6 sm:right-6">
        {minimized ? (
          <button
            type="button"
            onClick={() => setMinimized(false)}
            aria-label={`Show ${runningTasks.length} running task(s)`}
            title="Show running tasks"
            className="flex h-12 w-12 items-center justify-center rounded-full border border-brand-100 bg-white text-brand-600 shadow-xl transition hover:scale-105"
          >
            <Loader2 size={20} className="animate-spin" />
          </button>
        ) : (
          <AnimatePresence>
            {runningTasks.map((task) => (
              <motion.div
                key={task.task_id}
                initial={{ opacity: 0, x: 50, scale: 0.9 }}
                animate={{ opacity: 1, x: 0, scale: 1 }}
                exit={{ opacity: 0, x: 50, scale: 0.9 }}
                className="flex w-[calc(100vw-2rem)] max-w-72 items-center gap-3 rounded-3xl border border-brand-100 bg-white p-3 shadow-2xl backdrop-blur-xl sm:gap-4 sm:p-4"
                role="status"
                aria-live="polite"
              >
                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl bg-brand-50 text-brand-600">
                  <Loader2 size={20} className="animate-spin" />
                </div>
                <div className="min-w-0 flex-1">
                  <p className="text-[10px] font-black uppercase tracking-[0.2em] text-brand-500">
                    {task.task_kind === "report" ? "Generating Report" : "Active Scan"}
                  </p>
                  <p className="mt-0.5 truncate text-sm font-bold text-foreground" title={friendlyStatus(task)}>
                    {friendlyStatus(task)}
                  </p>
                </div>
                <div className="flex shrink-0 flex-col gap-1">
                  <button
                    type="button"
                    onClick={() => setSelectedTaskId(task.task_id)}
                    aria-label="Open live progress"
                    title="Open live progress"
                    className="flex h-7 w-7 items-center justify-center rounded-xl bg-bg-cream text-accent-dark transition-all hover:bg-brand-500 hover:text-white"
                  >
                    <Activity size={14} />
                  </button>
                  <button
                    type="button"
                    onClick={() => setMinimized(true)}
                    aria-label="Minimize"
                    title="Minimize"
                    className="flex h-7 w-7 items-center justify-center rounded-xl text-slate-400 transition-all hover:bg-slate-100 hover:text-slate-700"
                  >
                    <Minus size={14} />
                  </button>
                </div>
              </motion.div>
            ))}
          </AnimatePresence>
        )}
      </div>

      {selectedTaskId && (
        <AnalysisDialog
          taskId={selectedTaskId}
          url={selected ? projectUrl(selected.project_id) : ""}
          onClose={() => setSelectedTaskId(null)}
        />
      )}
    </>
  );
}
