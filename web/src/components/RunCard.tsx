import { useEffect, useState } from "react";
import { api, type Run, type RunStatus, type Step } from "../api";

interface Props {
  run: Run;
  onOpenImage: (url: string) => void;
  onActivity: () => void; // a step or bug arrived: the chat may scroll and the bug log refresh
  onFinished: () => void; // the run ended: reload the chat to show the agent's reply
}

const LIVE: RunStatus[] = ["queued", "running", "paused"];

/** One run inside the chat: its status, and its steps streaming in while it runs. */
export function RunCard({ run, onOpenImage, onActivity, onFinished }: Props) {
  const [status, setStatus] = useState<RunStatus>(run.status);
  const [steps, setSteps] = useState<Step[]>([]);
  const [open, setOpen] = useState(LIVE.includes(run.status));
  const [loaded, setLoaded] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [pausing, setPausing] = useState(false); // Pause clicked; the run holds after its current step
  const live = LIVE.includes(status);

  // A live run: listen to the server's event feed. EventSource reconnects by itself
  // after a dropped connection and resumes from the last event id it saw.
  useEffect(() => {
    if (!LIVE.includes(run.status)) return;
    const source = new EventSource(api.eventsUrl(run.id));
    source.addEventListener("status", (e) => {
      const next = JSON.parse((e as MessageEvent).data).status as RunStatus;
      setStatus(next);
      if (next !== "running") setPausing(false); // paused (the wait is over) or ended
    });
    source.addEventListener("step", (e) => {
      const step = JSON.parse((e as MessageEvent).data) as Step;
      setSteps((prev) => (prev.some((s) => s.id === step.id) ? prev : [...prev, step]));
      onActivity();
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
    // Subscribe once per run. The callbacks are left out of the dependency list on
    // purpose: they change on every parent render and only trigger reloads there.
  }, [run.id]);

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
      await api.cancel(run.id);
    } catch {
      setCancelling(false);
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
      await api.play(run.id); // the server announces "running" again over the event stream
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
            {finishedRun && finishedRun.input_tokens > 0 &&
              ` · ${(finishedRun.input_tokens + finishedRun.output_tokens).toLocaleString()} tokens`}
          </span>
        </button>
        {live && (
          <div className="run-controls">
            {status === "running" && (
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
                </p>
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
            </li>
          )}
          {live && status !== "paused" && (
            <li className="step pending">
              <span className="dot-pulse" aria-hidden />
              {status === "queued" ? "Waiting for the previous run to finish…" : "Working…"}
            </li>
          )}
          {!live && loaded && steps.length === 0 && <li className="step empty">No browser steps were recorded.</li>}
        </ol>
      )}
      {finishedRun?.error && <p className="run-error">{finishedRun.error}</p>}
    </section>
  );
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
  return `${s.action}${id}`;
}
