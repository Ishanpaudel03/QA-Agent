// Every call to the Python server goes through this file. The types mirror the
// JSON the routes in qa_agent/server.py return, so a field renamed on the server
// shows up here as a compile error instead of a blank screen.

export type Severity = "critical" | "major" | "minor" | "unrated";
export type RunMode = "explore" | "run";
// "paused" is never stored: the server announces it live while a run is held between steps.
export type RunStatus = "queued" | "running" | "paused" | "done" | "error" | "cancelled";
export type Verdict = "PASS" | "FAIL" | "BLOCKED";

export const SEVERITIES: Severity[] = ["critical", "major", "minor", "unrated"];

export type Engine = "openrouter" | "claude_code"; // who does the thinking: the server's own model, or your Claude Code

export interface EngineStatus {
  available: boolean;
  reason: string; // why not, when it is not available
  models?: string[]; // Claude Code only: the models you can pick
}

export interface Status {
  model: string;
  api_key_set: boolean;
  engines: { openrouter: EngineStatus; claude_code: EngineStatus };
  active_run: number | null;
  queued: number;
}

export interface Target {
  id: number;
  name: string;
  base_url: string;
  rules: string;
  created_at: string;
  logged_in: boolean;
}

export interface Conversation {
  id: number;
  target_id: number;
  title: string;
  created_at: string;
  updated_at: string;
  target_name?: string;
  bug_count?: number;
}

export interface Message {
  id: number;
  conversation_id: number;
  role: "user" | "agent";
  content: string;
  run_id: number | null;
  created_at: string;
}

export interface Run {
  id: number;
  conversation_id: number;
  mode: RunMode;
  goal: string;
  model: string;
  status: RunStatus;
  headed: number; // 1 = the browser window was visible
  max_steps: number; // the step budget this run was given
  verdict: Verdict | null;
  summary: string;
  error: string | null;
  input_tokens: number;
  output_tokens: number;
  // Time outside the steps (zero for runs made before it was measured): browser start, the final answer, closing.
  startup_ms: number;
  launch_ms: number;      // of startup: starting Chrome
  first_page_ms: number;  // of startup: loading the start page and waiting for it to settle
  finish_ms: number;
  closing_ms: number;
  rerun_of: number | null; // the run this one repeats ("Run again"), if any
  created_at: string;
  finished_at: string | null;
}

export interface Step {
  id: number;
  run_id: number;
  n: number;
  action: string;
  args: Record<string, unknown>;
  result: string;
  thought: string;
  screenshot_url: string | null;
  created_at: string;
  // Where the step's time went. All zero for steps recorded before this was measured.
  model_ms: number;
  act_ms: number;
  prompt_tokens: number;
  retries: number;
  retry_s: number;
  /** What the action was done to, e.g. `button "More actions"`. Empty for older steps and page-wide actions. */
  label: string;
  /** 0, or how firmly the repeat guard spoke up on this step: 1 warning, 2 told to stop repeating. */
  repeat_warning: number;
}

export interface Bug {
  id: number;
  run_id: number;
  source: "agent" | "auto";
  severity: Severity;
  title: string;
  steps_to_reproduce: string[];
  expected: string;
  actual: string;
  evidence: string;
  url: string;
  screenshot_url: string | null;
  created_at: string;
  /** Set when the tester marked this bug "intended", or a later bug matched an intended item. */
  intended_id: number | null;
}

/** Something the tester said is intended behaviour of a site; the agent is told about it on every run there. */
export interface IntendedItem {
  id: number;
  target_id: number;
  title: string;
  expected: string;
  actual: string;
  url_path: string;
  note: string;
  source_bug_id: number | null;
  created_at: string;
  last_matched_at: string | null;
}

export interface ConversationDetail {
  conversation: Conversation;
  target: Target;
  messages: Message[];
  runs: Run[];
}

export interface RunDetail {
  run: Run;
  steps: Step[];
  bugs: Bug[];
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    // FastAPI puts the reason in `detail`: a string, or a list of field errors (422).
    let detail = `${res.status} ${res.statusText}`;
    try {
      const data = (await res.json()) as { detail?: unknown };
      if (typeof data.detail === "string") detail = data.detail;
      else if (Array.isArray(data.detail))
        detail = data.detail
          .map((d: { loc?: unknown[]; msg?: string }) => `${(d.loc ?? []).slice(1).join(".")}: ${d.msg ?? ""}`)
          .join("; ");
    } catch {
      /* not JSON: keep the status text */
    }
    throw new Error(detail);
  }
  return (res.status === 204 ? undefined : await res.json()) as T;
}

export const api = {
  status: () => request<Status>("GET", "/api/status"),

  targets: () => request<Target[]>("GET", "/api/targets"),
  createTarget: (t: { name: string; base_url: string; rules: string }) =>
    request<Target>("POST", "/api/targets", t),
  updateTarget: (id: number, t: Partial<Pick<Target, "name" | "base_url" | "rules">>) =>
    request<Target>("PATCH", `/api/targets/${id}`, t),
  login: (id: number, login_url?: string) =>
    request<Target>("POST", `/api/targets/${id}/login`, { login_url: login_url || null }),

  conversations: () => request<Conversation[]>("GET", "/api/conversations"),
  createConversation: (target_id: number) =>
    request<Conversation>("POST", "/api/conversations", { target_id }),
  conversation: (id: number) => request<ConversationDetail>("GET", `/api/conversations/${id}`),
  setConversationTarget: (id: number, target_id: number) =>
    request<Conversation>("PATCH", `/api/conversations/${id}`, { target_id }),
  deleteConversation: (id: number) => request<void>("DELETE", `/api/conversations/${id}`),
  send: (id: number, text: string, mode: RunMode, show_browser: boolean, max_steps?: number,
         engine?: Engine, claude_model?: string) =>
    request<{ message: Message; run: Run }>("POST", `/api/conversations/${id}/messages`,
      { text, mode, show_browser, ...(max_steps != null ? { max_steps } : {}),
        ...(engine ? { engine, ...(engine === "claude_code" && claude_model ? { claude_model } : {}) } : {}) }),
  bugs: (id: number) => request<Bug[]>("GET", `/api/conversations/${id}/bugs`),
  clearBugs: (id: number) => request<void>("DELETE", `/api/conversations/${id}/bugs`),
  markIntended: (bugId: number, note: string) => request<Bug>("POST", `/api/bugs/${bugId}/intended`, { note }),
  unmarkIntended: (bugId: number) => request<Bug>("DELETE", `/api/bugs/${bugId}/intended`),
  intended: (targetId: number) => request<IntendedItem[]>("GET", `/api/targets/${targetId}/intended`),
  deleteIntended: (id: number) => request<void>("DELETE", `/api/intended/${id}`),
  bugsCsvUrl: (id: number) => `/api/conversations/${id}/bugs.csv`,

  run: (id: number) => request<RunDetail>("GET", `/api/runs/${id}`),
  cancel: (id: number) => request<{ cancelling: boolean }>("POST", `/api/runs/${id}/cancel`),
  pause: (id: number) => request<{ pausing: boolean }>("POST", `/api/runs/${id}/pause`),
  // `note`: what you did while it was paused and what the agent should do next (the server keeps at most 2000 characters)
  play: (id: number, note?: string) =>
    request<{ playing: boolean }>("POST", `/api/runs/${id}/play`, note?.trim() ? { note: note.trim() } : undefined),
  // "Run again": the same text as a new run in this chat. Blank settings mean "as the original run".
  // `text`: the run's text after you edited it; leave it out to repeat the text as it was
  rerun: (id: number, opts: { mode: RunMode; max_steps?: number; show_browser?: boolean; text?: string;
                              engine?: Engine; claude_model?: string }) =>
    request<{ message: Message; run: Run; messages: Message[]; runs: Run[] }>("POST", `/api/runs/${id}/rerun`, opts),
  eventsUrl: (id: number) => `/api/runs/${id}/events`,
};
