import { useEffect, useState } from "react";
import { api, SEVERITIES, type Bug, type IntendedItem, type Severity } from "../api";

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
  targetId: number;
  bugs: Bug[];
  onBugChanged: (bug: Bug) => void;   // one bug came back from the server with a new intended mark
  onReloadBugs: () => void;           // something changed behind several bugs at once
  onCleared: () => void;
  onOpenImage: (url: string) => void;
  onClose: () => void;
}

/** The chat's bug log: every bug from every run in this chat, most severe first. */
export function BugPanel({ conversationId, targetId, bugs, onBugChanged, onReloadBugs, onCleared, onOpenImage, onClose }: Props) {
  const [severity, setSeverity] = useState<Severity | "all">("all");
  const [showAuto, setShowAuto] = useState(false);
  const [showIntended, setShowIntended] = useState(false);
  const [note, setNote] = useState<Record<number, string>>({});   // the "why" being typed, per bug
  const [busyId, setBusyId] = useState<number | null>(null);
  const [error, setError] = useState("");
  // What the tester has marked intended on this SITE (it outlives this chat); loaded when the list is opened.
  const [site, setSite] = useState<IntendedItem[] | null>(null);
  const [siteOpen, setSiteOpen] = useState(false);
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

  // Bugs marked intended (or matching something marked) are filed away, not deleted: they come back with the toggle.
  const intendedCount = bugs.filter((b) => b.source === "agent" && b.intended_id !== null).length;
  const agentBugs = bugs.filter((b) => b.source === "agent" && (showIntended || b.intended_id === null));
  const autoCount = bugs.filter((b) => b.source !== "agent").length;
  const pool = showAuto ? [...agentBugs, ...bugs.filter((b) => b.source !== "agent")] : agentBugs;
  const shown = severity === "all" ? pool : pool.filter((b) => b.severity === severity);
  const count = (s: Severity) => pool.filter((b) => b.severity === s).length;

  // Opens what is on screen (so it respects the severity filter); already-open bugs stay open.
  function expandAll() {
    setOpenIds((prev) => new Set([...prev, ...shown.map((b) => b.id)]));
  }

  async function loadSite() {
    try { setSite(await api.intended(targetId)); } catch (e) { setError((e as Error).message); }
  }

  async function toggleIntended(b: Bug, checked: boolean) {
    if (busyId !== null) return;
    setBusyId(b.id);
    setError("");
    try {
      const updated = checked ? await api.markIntended(b.id, (note[b.id] ?? "").trim()) : await api.unmarkIntended(b.id);
      onBugChanged(updated);
      if (siteOpen) void loadSite();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusyId(null);
    }
  }

  async function removeSiteItem(id: number) {
    if (!confirm("Forget this? The agent will report it again if it sees it, and bugs matched to it return to the list.")) return;
    try {
      await api.deleteIntended(id);
      await loadSite();
      onReloadBugs();
    } catch (e) {
      setError((e as Error).message);
    }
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
        <h2>Bug log <span className="count">{agentBugs.filter((b) => b.intended_id === null).length}</span></h2>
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

      {intendedCount > 0 && (
        <label className="auto-toggle">
          <input type="checkbox" checked={showIntended} onChange={(e) => setShowIntended(e.target.checked)} />
          Include {intendedCount} bug{intendedCount === 1 ? "" : "s"} marked or matched as intended
        </label>
      )}
      {error && <p className="bug-error" role="alert">{error}</p>}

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
            <li key={b.id} className={`bug sev-${b.severity}${b.intended_id !== null ? " is-intended" : ""}`}>
              <button className="bug-row" onClick={() => toggleOpen(b.id)} aria-expanded={open}>
                <span className="sev">{b.intended_id !== null ? "intended" : b.severity}</span>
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
                  {b.source === "agent" && (
                    <div className="intended-box">
                      <label>
                        <input
                          type="checkbox"
                          checked={b.intended_id !== null}
                          disabled={busyId === b.id}
                          onChange={(e) => toggleIntended(b, e.target.checked)}
                        />
                        It's intended, not a bug
                      </label>
                      {b.intended_id === null && (
                        <input
                          className="intended-note"
                          type="text"
                          maxLength={1000}
                          placeholder="Why? (optional, the agent reads this)"
                          value={note[b.id] ?? ""}
                          onChange={(e) => setNote({ ...note, [b.id]: e.target.value })}
                        />
                      )}
                      <span className="caveat">
                        {b.intended_id === null
                          ? "Remembered for this whole site, so future chats won't report it again."
                          : "Remembered for this site. Untick to forget it."}
                      </span>
                    </div>
                  )}
                </div>
              )}
            </li>
          );
        })}
      </ul>

      <details
        className="site-intended"
        open={siteOpen}
        onToggle={(e) => {
          const isOpen = (e.currentTarget as HTMLDetailsElement).open;
          setSiteOpen(isOpen);
          if (isOpen) void loadSite();
        }}
      >
        <summary>Intended on this site{site ? ` (${site.length})` : ""}</summary>
        {site && site.length === 0 && <p className="bug-empty">Nothing marked yet.</p>}
        <ul>
          {(site ?? []).map((i) => (
            <li key={i.id}>
              <span className="bug-title">{i.title}</span>
              {i.url_path && <span className="bug-url"> {i.url_path}</span>}
              {i.note && <span className="caveat"> {i.note}</span>}
              <button className="btn small ghost" onClick={() => removeSiteItem(i.id)}>Forget</button>
            </li>
          ))}
        </ul>
      </details>
    </aside>
  );
}
