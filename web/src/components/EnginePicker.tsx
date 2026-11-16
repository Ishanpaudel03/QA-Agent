import type { Engine } from "../api";
import { ENGINE_NAMES, FALLBACK_CLAUDE_MODELS, resolveEngine, type Engines } from "../engines";

interface PickerProps {
  engines: Engines;
  engine: Engine; // already resolved with resolveEngine
  onEngine: (e: Engine) => void;
  model: string; // the Claude model (used only for Claude Code)
  onModel: (m: string) => void;
}

/** "Our model | Claude Code" and, for Claude Code, a model dropdown. Shared by the chat box and "Run again". */
export function EnginePicker({ engines, engine, onEngine, model, onModel }: PickerProps) {
  const { usable } = resolveEngine(engines, engine);
  const models = engines?.claude_code.models ?? FALLBACK_CLAUDE_MODELS;
  return (
    <>
      <div className="segmented" role="radiogroup" aria-label="Who does the thinking">
        {(["openrouter", "claude_code"] as const).map((e) => (
          <button key={e} type="button" role="radio" aria-checked={engine === e}
            className={engine === e ? "on" : ""} onClick={() => onEngine(e)}
            title={usable(e) ? undefined : engines?.[e].reason}>
            {ENGINE_NAMES[e]}
          </button>
        ))}
      </div>
      {engine === "claude_code" && (
        <select aria-label="Claude model" value={model} onChange={(e) => onModel(e.target.value)}>
          {models.map((m) => <option key={m} value={m}>{m.charAt(0).toUpperCase() + m.slice(1)}</option>)}
        </select>
      )}
    </>
  );
}

/** Why the chosen engine cannot be used, and what to do instead. Nothing when it can be used. */
export function EngineWarning({ engines, engine }: { engines: Engines; engine: Engine }) {
  const { other, usable, blocked } = resolveEngine(engines, engine);
  if (!blocked || !engines) return null;
  return (
    <p className="warn">
      {ENGINE_NAMES[engine]} is not available: {engines[engine].reason}{" "}
      {usable(other)
        ? `Choose ${ENGINE_NAMES[other]} above instead.`
        : "You can also connect Claude Code, Claude Desktop or Cursor to qa-agent from outside and let them run the test " +
          "(see \"Use it from Claude Code, Claude Desktop or Cursor\" in the README). Their runs appear here afterwards."}
    </p>
  );
}
