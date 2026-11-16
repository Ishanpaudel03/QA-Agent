import { useEffect, useState } from "react";
import { api, type Engine, type Run, type RunMode, type RunStatus, type Step } from "../api";
import { engineOfRun, resolveEngine, type Engines } from "../engines";
import { EnginePicker, EngineWarning } from "./EnginePicker";

interface Props {
  run: Run;
  environment: string; // the chat's current site, named in the "Run again" chooser
  engines: Engines; // which engines this computer can use, for the "Run again" chooser
  onOpenImage: (url: string) => void;
  onActivity: () => void; // a step or bug arrived: the chat may scroll and the bug log refresh
  onFinished: () => void; // the run ended: reload the chat to show the agent's reply
}

const LIVE: RunStatus[] = ["queued", "running", "paused"];
const MAX_TEXT_CHARS = 20000; // same limit as the server's message text
const CASE_HEADER = /^Case \d+ of \d+: /; // the header the splitter writes; same rule as the server

/** One run inside the chat: its status, and its steps streaming in while it runs. */
export function RunCard({ run, environment, engines, onOpenImage, onActivity, onFinished }: Props) {
  const [status, setStatus] = useState<RunStatus>(run.status);
  const [steps, setSteps] = useState<Step[]>([]);
  const [open, setOpen] = useState(LIVE.includes(run.status));
  const [loaded, setLoaded] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [pausing, setPausing] = useState(false); // Pause clicked; the run holds after its current step
  const [retryNote, setRetryNote] = useState(""); // the model is slow or rate-limited and the server is retrying
  const live = LIVE.includes(status);
  // "Run again": a small form under the header, opened from a finished run.
  const [chooser, setChooser] = useState(false);
  const [again, setAgain] = useState<RunMode>(run.mode);
  const [againSteps, setAgainSteps] = useState(String(run.max_steps));
  const [againBrowser, setAgainBrowser] = useState(run.headed === 1);
  const [starting, setStarting] = useState(false);
  const [againError, setAgainError] = useState("");
  const [againText, setAgainText] = useState(run.goal); // the text to run again: edit it before pressing Start
  // Run again starts from how THIS run was made (its engine and Claude model), not from the chat box's remembered choice.
  const original = engineOfRun(run.model);
  const [againEngine, setAgainEngine] = useState<Engine>(original.engine);
  const [againModel, setAgainModel] = useState(original.claudeModel ?? "sonnet");
  const { engine: chosenEngine, blocked: engineBlocked } = resolveEngine(engines, againEngine);
  const [playNote, setPlayNote] = useState("");         // what you did while paused, sent with Play

  // A card without a stream (queued, or after its run ended) learns of changes only from the chat
  // reload: a queued run that was cancelled or has started, a run that has finished.
  useEffect(() => {
    setStatus((cur) => (cur === "queued" || !LIVE.includes(run.status) ? run.status : cur));
  }, [run.status]);

  // Only a run that is executing holds a stream. Every open stream uses one of the browser's
  // 6 connections per host, so with many queued runs holding one each, Cancel, screenshots and
  // reloads could no longer get through. A queued run has nothing to say yet anyway.
  const streaming = run.status === "running" || run.status === "paused";

  // A live run: listen to the server's event feed. EventSource reconnects by itself
  // after a dropped connection and resumes from the last event id it saw.
  useEffect(() => {
    if (!streaming) return;
    const source = new EventSource(api.eventsUrl(run.id));
    source.addEventListener("status", (e) => {
      const next = JSON.parse((e as MessageEvent).data).status as RunStatus;
      setStatus(next);
      if (next !== "running") setPausing(false); // paused (the wait is over) or ended
    });
    source.addEventListener("step", (e) => {
      const step = JSON.parse((e as MessageEvent).data) as Step;
      setSteps((prev) => (prev.some((s) => s.id === step.id) ? prev : [...prev, step]));
      setRetryNote(""); // the model answered, so the wait is over
      onActivity();
    });
    source.addEventListener("retry", (e) => {
      const r = JSON.parse((e as MessageEvent).data) as { attempt: number; of: number; in_s: number; reason: string };
      setRetryNote(`The model is slow or rate-limited (${r.reason}). Retrying in ${r.in_s}s, attempt ${r.attempt} of ${r.of}.`);
    });
    source.addEventListener("bug", () => onActivity());
    source.addEventListener("done", (e) => {
      const done = JSON.parse((e as MessageEvent).data) as Run | null;
      setStatus(done?.status ?? "done");
      setLoaded(true);
      source.close(); // otherwise EventSource would reconnect and wait forever
      onFinished();
    });
    return () => source.close();
    // Subscribe when the run starts executing. The callbacks are left out of the dependency list on
    // purpose: they change on every parent render and only trigger reloads there.
  }, [run.id, streaming]);

  // A finished run: load its steps only when someone opens it.
  useEffect(() => {
    if (!open || live || loaded) return;
    api.run(run.id).then((d) => {
      setSteps(d.steps);
      setLoaded(true);
    });
  }, [open, live, loaded, run.id]);

  async function cancel() {
    setCancelling(true);
    try {
      const r = await api.cancel(run.id);
      if (!r.cancelling) onFinished(); // it was only queued, so it is already cancelled: just reload the chat
    } catch {
      setCancelling(false);
    }
  }

  async function runAgain() {
    const n = againSteps.trim() === "" ? undefined : Number(againSteps);
    if (n !== undefined && (!Number.isInteger(n) || n < 1 || n > 200)) {
      setAgainError("Max steps must be a whole number from 1 to 200.");
      return;
    }
    if (!againText.trim()) {
      setAgainError("The text to run can't be empty.");
      return;
    }
    if (againText.length > MAX_TEXT_CHARS) {
      setAgainError(`The text is too long: at most ${MAX_TEXT_CHARS} characters.`);
      return;
    }
    if (engineBlocked) return; // the form already says why; Start is disabled too
    setStarting(true);
    setAgainError("");
    try {
      await api.rerun(run.id, {
        mode: again, max_steps: n, show_browser: againBrowser,
        text: againText === run.goal ? undefined : againText, // unchanged: the server repeats the stored text
        engine: chosenEngine, ...(chosenEngine === "claude_code" ? { claude_model: againModel } : {}),
      });
      setChooser(false);
      onFinished(); // reload the chat: the new message and run appear at the bottom
    } catch (e) {
      setAgainError((e as Error).message);
    } finally {
      setStarting(false);
    }
  }

  async function pause() {
    setPausing(true);
    try {
      await api.pause(run.id);
    } catch {
      setPausing(false); // e.g. the run finished a moment ago
    }
  }

  async function play() {
    try {
      await api.play(run.id, playNote); // the server announces "running" again over the event stream
      setPlayNote("");
    } catch { /* not paused any more: the next status event corrects the card */ }
  }

  const finishedRun = !live ? run : null;
  return (
    <section className={`run run-${status}`} aria-label={`Run ${run.id}`}>
      <header className="run-head">
        <button className="run-toggle" onClick={() => setOpen(!open)} aria-expanded={open}>
          <span className="chev" aria-hidden>{open ? "▾" : "▸"}</span>
          <span className="tag">{run.mode === "explore" ? "Explore" : "Test case"}{run.headed ? " · visible" : ""}</span>
          <span className="run-id">Run #{run.id}</span>
          <StatusPill status={status} verdict={finishedRun?.verdict ?? null} />
          <span className="run-meta">
            {steps.length > 0 && `${steps.length} step${steps.length === 1 ? "" : "s"}`}
            {timeTotals(steps)}
            {finishedRun && finishedRun.startup_ms > 0 && (
              <span title="setup: starting the browser, loading the first page, reading it. wrap-up: the model's final answer, closing the browser and saving the report.">
                {` · setup ${secs(finishedRun.startup_ms)}`}
                {finishedRun.launch_ms + finishedRun.first_page_ms > 0 &&
                  ` (browser ${secs(finishedRun.launch_ms)}, first page ${secs(finishedRun.first_page_ms)})`}
                {` · wrap-up ${secs(finishedRun.finish_ms + finishedRun.closing_ms)}`}
              </span>
            )}
            {finishedRun && finishedRun.input_tokens > 0 &&
              ` · ${(finishedRun.input_tokens + finishedRun.output_tokens).toLocaleString()} tokens`}
            {run.model.startsWith("claude-code:") && ` · Claude Code (${run.model.slice("claude-code:".length)})`}
            {run.rerun_of != null && ` · ↻ re-run of #${run.rerun_of}`}
          </span>
        </button>
        {!live && (
          <div className="run-controls">
            <button className="btn small ghost" onClick={() => setChooser(!chooser)} aria-expanded={chooser}
              title="Run this text again, as an exploration or as a test case">
              ↻ Run again
            </button>
          </div>
        )}
        {live && (
          <div className="run-controls">
            {status === "running" && !run.model.startsWith("claude-code:") && (
              <button className="btn small ghost" onClick={pause} disabled={pausing || cancelling}
                title="Hold the run after its current step. No model calls are made while it is paused.">
                {pausing ? "Pausing after this step…" : "⏸ Pause"}
              </button>
            )}
            {status === "paused" && (
              <button className="btn small primary" onClick={play}>▶ Play</button>
            )}
            <button className="btn small ghost" onClick={cancel} disabled={cancelling}>
              {cancelling ? "Stopping after this step…" : "Cancel"}
            </button>
          </div>
        )}
      </header>

      {chooser && !live && (
        <form className="rerun" onSubmit={(e) => { e.preventDefault(); runAgain(); }}>
          <p className="rerun-title">Run #{run.id} again on <b>{environment}</b></p>
          <div className="rerun-row">
            <div className="segmented" role="radiogroup" aria-label="Run again as">
              {(["explore", "run"] as const).map((m) => (
                <button key={m} type="button" role="radio" aria-checked={again === m}
                  className={again === m ? "on" : ""} onClick={() => setAgain(m)}>
                  {m === "explore" ? "Explore" : "Test case"}
                </button>
              ))}
            </div>
            <EnginePicker engines={engines} engine={chosenEngine} model={againModel}
              onEngine={setAgainEngine} onModel={setAgainModel} />
            <label className="switch" title="Open a visible Chrome window for this run, so you can watch the agent">
              <input type="checkbox" checked={againBrowser} onChange={(e) => setAgainBrowser(e.target.checked)} />
              Show browser
            </label>
            <label className="steps-field" title="How many steps the agent may take. Each step is one model call.">
              Max steps
              <input type="number" min={1} max={200} value={againSteps} onChange={(e) => setAgainSteps(e.target.value)} />
            </label>
          </div>
          <label className="rerun-text">
            {again === "run" ? "Test case" : "Focus"} to run: edit it first if you want to change it
            <textarea value={againText} onChange={(e) => setAgainText(e.target.value)} rows={8} />
          </label>
          {againText !== run.goal && (
            <p className="rerun-hint">
              Edited. This run keeps the new text; run #{run.id} keeps its own.{" "}
              <button type="button" className="linklike" onClick={() => setAgainText(run.goal)}>Undo my changes</button>
            </p>
          )}
          <EngineWarning engines={engines} engine={chosenEngine} />
          {chosenEngine === "claude_code" ? (
            <p className="rerun-hint">
              Runs with your Claude login on this computer (Claude Code). No Pause for these runs, and a text with
              several test cases is not split: it runs as one, so repeat one case at a time.
            </p>
          ) : (
            again === "run" && (
              <p className="rerun-hint">
                {CASE_HEADER.test(run.goal)
                  ? "This is already a single case, so it runs as one test case."
                  : "If the text holds several test cases, it is split into one run per case, each with its own verdict and step budget."}
              </p>
            )
          )}
          {again !== run.mode && (
            <p className="rerun-hint">
              {run.mode === "explore"
                ? "This run was an exploration, so its text is a focus, not steps and expected results. As a test case the agent follows it literally and may end BLOCKED."
                : "The test case becomes the focus of an exploration: the agent looks for bugs around it instead of checking each expected result."}
            </p>
          )}
          {againError && <p className="warn" role="alert">{againError}</p>}
          <div className="rerun-row">
            <button type="submit" className="btn small primary" disabled={starting || engineBlocked}>{starting ? "Starting…" : "Start"}</button>
            <button type="button" className="btn small ghost" onClick={() => setChooser(false)}>Cancel</button>
          </div>
        </form>
      )}

      {open && (
        <ol className="steps">
          {steps.map((s) => (
            <li key={s.id} className="step">
              <span className="step-n">{s.n}</span>
              <div className="step-body">
                {s.thought && <p className="thought">{s.thought}</p>}
                <p className="action">
                  <code>{describe(s)}</code>
                  <span className={s.result.startsWith("ERROR") ? "result err" : "result"}>{s.result}</span>
                  {s.repeat_warning > 0 && (
                    <span
                      className={s.repeat_warning > 1 ? "repeat-badge firm" : "repeat-badge"}
                      title="The agent did this again and got the same page as before; it was told to move on."
                    >
                      {s.repeat_warning > 1 ? "repeat: told to stop" : "repeat warning"}
                    </span>
                  )}
                </p>
                {measured(s) && (
                  <p className={s.model_ms > SLOW_MS || s.retries > 0 ? "timing slow" : "timing"}
                    title="model: the call that chose this step. page: the browser acting, waiting for the page to settle, screenshot and reading it. tokens: size of the request sent to the model.">
                    model {secs(s.model_ms)} · page {secs(s.act_ms)}
                    {s.prompt_tokens > 0 && ` · ${tokens(s.prompt_tokens)} tokens`}
                    {s.retries > 0 && ` · retried ${s.retries}× (${s.retry_s}s waiting)`}
                  </p>
                )}
              </div>
              {s.screenshot_url && (
                <button className="thumb" onClick={() => onOpenImage(s.screenshot_url!)} aria-label={`Screenshot of step ${s.n}`}>
                  <img src={s.screenshot_url} alt="" loading="lazy" />
                </button>
              )}
            </li>
          ))}
          {live && status === "paused" && (
            <li className="step paused-note">
              Paused. {run.headed
                ? "The browser window is still open: fix what you need there (close a popup, log in), then press Play."
                : "This run is hidden, so there is no window to change; Pause just holds it."}
              {" "}It stops by itself after 30 minutes.
              <label className="play-note">
                Note for the agent (optional): what you did and what it should do next
                <textarea value={playNote} onChange={(e) => setPlayNote(e.target.value)} rows={2} maxLength={2000}
                  placeholder="For example: I opened the quote's share page; continue there and pay with the Finix test card." />
              </label>
            </li>
          )}
          {live && status !== "paused" && (
            <li className="step pending">
              <span className="dot-pulse" aria-hidden />
              {status === "queued" ? "Waiting for the previous run to finish…" : retryNote || "Working…"}
            </li>
          )}
          {!live && loaded && steps.length === 0 && <li className="step empty">No browser steps were recorded.</li>}
        </ol>
      )}
      {finishedRun?.error && <p className="run-error">{finishedRun.error}</p>}
    </section>
  );
}

const SLOW_MS = 15000; // a model call slower than this is highlighted

/** Steps recorded before timing existed have all zeros: show nothing for them instead of "0.0s". */
function measured(s: Step): boolean {
  return s.model_ms > 0 || s.act_ms > 0;
}

function secs(ms: number): string {
  const s = ms / 1000;
  return s < 10 ? `${s.toFixed(1)}s` : `${Math.round(s)}s`;
}

function tokens(n: number): string {
  return n < 1000 ? String(n) : `${(n / 1000).toFixed(1)}k`;
}

/** The run's time split, e.g. " · model 142s · page 61s": which side is slow, at a glance. */
function timeTotals(steps: Step[]): string {
  const withTiming = steps.filter(measured);
  if (withTiming.length === 0) return "";
  const model = withTiming.reduce((sum, s) => sum + s.model_ms, 0);
  const page = withTiming.reduce((sum, s) => sum + s.act_ms, 0);
  return ` · model ${secs(model)} · page ${secs(page)}`;
}

function StatusPill({ status, verdict }: { status: RunStatus; verdict: string | null }) {
  if (status === "done" && verdict) return <span className={`pill v-${verdict.toLowerCase()}`}>{verdict}</span>;
  const label: Record<RunStatus, string> = {
    queued: "Queued", running: "Running", paused: "Paused", done: "Done", error: "Error", cancelled: "Cancelled",
  };
  return <span className={`pill s-${status}`}>{label[status]}</span>;
}

/** A short, human-readable form of the tool call: click [4], type [7] "hello", navigate https://… */
function describe(s: Step): string {
  const a = s.args;
  const id = typeof a.element_id === "number" ? ` [${a.element_id}]` : "";
  if (s.action === "type") return `type${id} "${String(a.text ?? "")}"${a.press_enter ? " ⏎" : ""}`;
  if (s.action === "navigate") return `navigate ${String(a.url ?? "")}`;
  if (s.action === "select_option") return `select${id} "${String(a.option ?? "")}"`;
  if (s.action === "press_key") return `press ${String(a.key ?? "")}`;
  if (s.action === "scroll") return `scroll ${String(a.direction ?? "down")}`;
  if (s.action === "wait") return `wait ${String(a.seconds ?? "")}s`;
  // The label makes a run's repeated clicks readable: "click [29] button "More actions"" five times is a loop.
  return `${s.action}${id}${s.label ? ` ${s.label}` : ""}`;
}
