import type { Engine, Status } from "./api";

export type Engines = Status["engines"] | null; // null until the server has answered

export const ENGINE_NAMES: Record<Engine, string> = { openrouter: "Our model", claude_code: "Claude Code" };
export const FALLBACK_CLAUDE_MODELS = ["sonnet", "opus", "haiku"];

/** The engine to use, given the one the tester chose (or the run being repeated used).
 *
 * Until the server answers, behave as before (our model). A choice that is not usable on this computer falls back
 * to the other engine, if that one works, so a form is never stuck on a dead choice. */
export function resolveEngine(engines: Engines, chosen: Engine) {
  const usable = (e: Engine) => (engines ? engines[e].available : e === "openrouter");
  const other: Engine = chosen === "openrouter" ? "claude_code" : "openrouter";
  const engine: Engine = usable(chosen) || !usable(other) ? chosen : other;
  return { engine, other, usable, blocked: !usable(engine) };
}

/** A run's `model` label says which engine ran it: "claude-code:sonnet" or "<provider>:<model>". */
export function engineOfRun(model: string): { engine: Engine; claudeModel: string | null } {
  return model.startsWith("claude-code:")
    ? { engine: "claude_code", claudeModel: model.slice("claude-code:".length) }
    : { engine: "openrouter", claudeModel: null };
}
