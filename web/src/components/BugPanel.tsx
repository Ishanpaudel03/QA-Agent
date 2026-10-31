import { useEffect, useState } from "react";
import { api, SEVERITIES, type Bug, type Severity } from "../api";

// The panel's width is kept in a CSS variable on the page root and remembered
// between sessions. 280px keeps the content readable; the max leaves room so the
// sidebar and chat can never be squeezed away.
const WIDTH_KEY = "qa-agent.bugsWidth";
const MIN_WIDTH = 280;
const KEEP_FOR_REST = 520; // px reserved for sidebar + chat

function setBugsWidth(px: number) {
  document.documentElement.style.setProperty("--bugs-w", `${px}px`);
}

interface Props {
  conversationId: number;
  bugs: Bug[];
  onCleared: () => void;
  onOpenImage: (url: string) => void;
  onClose: () => void;
}

/** The chat's bug log: every bug from every run in this chat, most severe first. */
export function BugPanel({ conversationId, bugs, onCleared, onOpenImage, onClose }: Props) {
  const [severity, setSeverity] = useState<Severity | "all">("all");
  const [showAuto, setShowAuto] = useState(false);
  // A set, not a single id, so several bugs can be open side by side to compare them.
  const [openIds, setOpenIds] = useState<Set<number>>(new Set());
  const [clearing, setClearing] = useState(false);

  // Restore the saved width once, on first render.
  useEffect(() => {
    try {
      const saved = localStorage.getItem(WIDTH_KEY);
      if (saved) setBugsWidth(Number(saved));
    } catch { /* private mode: keep the default width */ }
  }, []);

  // Drag the left-edge handle to resize. The panel is flush to the window's right
  // edge, so its width is simply the distance from the pointer to that edge.
  function startResize(e: React.PointerEvent) {
    e.preventDefault();
    let width = 0;
    const onMove = (ev: PointerEvent) => {
      const max = Math.max(MIN_WIDTH, window.innerWidth - KEEP_FOR_REST);
      width = Math.min(max, Math.max(MIN_WIDTH, window.innerWidth - ev.clientX));
      setBugsWidth(width);
    };
    const stop = () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", stop);
      document.body.style.userSelect = "";
      if (width) try { localStorage.setItem(WIDTH_KEY, String(width)); } catch { /* private mode */ }
    };
    document.body.style.userSelect = "none"; // don't select text while dragging
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", stop);
  }

  function toggleOpen(id: number) {
    // Copy first: React only re-renders when it sees a new object, not an edited one.
    setOpenIds((prev) => {
      const next = new Set(prev);
      if (!next.delete(id)) next.add(id);
      return next;
    });
  }

  const agentBugs = bugs.filter((b) => b.source === "agent");
  const autoCount = bugs.length - agentBugs.length;
  const pool = showAuto ? bugs : agentBugs;
  const shown = severity === "all" ? pool : pool.filter((b) => b.severity === severity);
  const count = (s: Severity) => pool.filter((b) => b.severity === s).length;

  // Opens what is on screen (so it respects the severity filter); already-open bugs stay open.
  function expandAll() {
    setOpenIds((prev) => new Set([...prev, ...shown.map((b) => b.id)]));
  }

  async function clearBugs() {
    if (bugs.length === 0 || clearing) return;
    if (!confirm("Clear the bug log? New runs will start with an empty report.")) return;
    setClearing(true);
    try {
      await api.clearBugs(conversationId);
      setOpenIds(new Set());
      onCleared();
    } finally {
      setClearing(false);
    }
  }

  return (
    <aside className="bugs" aria-label="Bug log">
      <div
        className="bugs-resizer"
        onPointerDown={startResize}
        role="separator"
        aria-orientation="vertical"
        aria-label="Resize bug log"
        title="Drag to resize"
      />
      <header className="bugs-head">
        <h2>Bug log <span className="count">{agentBugs.length}</span></h2>
        <div className="bugs-actions">
          <button
            className="btn small ghost"
            onClick={clearBugs}
            disabled={bugs.length === 0 || clearing}
            title="Clear bug log"
            aria-label="Clear bug log"
          >
            ↻
          </button>
          <a className="btn small ghost" href={api.bugsCsvUrl(conversationId)} download>Export CSV</a>
          <button className="btn small ghost close-bugs" onClick={onClose} aria-label="Close bug log">✕</button>
        </div>
      </header>

      <div className="filters" role="group" aria-label="Filter by severity">
        <button className={severity === "all" ? "chip on" : "chip"} onClick={() => setSeverity("all")}>
          All {pool.length}
        </button>
        {SEVERITIES.map((s) =>
          count(s) > 0 ? (
            <button key={s} className={`chip sev-${s} ${severity === s ? "on" : ""}`} onClick={() => setSeverity(s)}>
              {s} {count(s)}
            </button>
          ) : null,
        )}
      </div>
      {autoCount > 0 && (
        <label className="auto-toggle">
          <input id="show-auto" type="checkbox" checked={showAuto} onChange={(e) => setShowAuto(e.target.checked)} />
          Include {autoCount} auto-detected console/network error{autoCount === 1 ? "" : "s"}
        </label>
      )}

      {shown.length > 0 && (
        <div className="bug-tools">
          <button className="btn small ghost" onClick={expandAll}>Expand all</button>
          <button className="btn small ghost" onClick={() => setOpenIds(new Set())} disabled={openIds.size === 0}>
            Collapse all
          </button>
        </div>
      )}

      <ul className="bug-list">
        {shown.length === 0 && (
          <li className="bug-empty">
            {bugs.length === 0 ? "No bugs yet. They appear here the moment the agent reports them." : "Nothing at this severity."}
          </li>
        )}
        {shown.map((b) => {
          const open = openIds.has(b.id);
          return (
            <li key={b.id} className={`bug sev-${b.severity}`}>
              <button className="bug-row" onClick={() => toggleOpen(b.id)} aria-expanded={open}>
                <span className="sev">{b.severity}</span>
                <span className="bug-title">{b.title}</span>
                <span className="bug-run">#{b.run_id}</span>
              </button>
              {open && (
                <div className="bug-detail">
                  {b.steps_to_reproduce.length > 0 && (
                    <>
                      <h3>Steps to reproduce</h3>
                      <ol>{b.steps_to_reproduce.map((s, i) => <li key={i}>{s}</li>)}</ol>
                    </>
                  )}
                  {b.expected && <p><b>Expected</b> {b.expected}</p>}
                  {b.actual && <p><b>Actual</b> {b.actual}</p>}
                  {b.evidence && <p><b>Evidence</b> <q>{b.evidence}</q></p>}
                  {b.url && <p className="bug-url"><b>URL</b> {b.url}</p>}
                  {b.screenshot_url && (
                    <button className="bug-shot" onClick={() => onOpenImage(b.screenshot_url!)}>
                      <img src={b.screenshot_url} alt={`Screenshot for: ${b.title}`} loading="lazy" />
                    </button>
                  )}
                  {b.source === "agent" && <p className="caveat">A candidate: check the evidence before filing it.</p>}
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </aside>
  );
}
