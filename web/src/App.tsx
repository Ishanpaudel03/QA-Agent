import { useCallback, useEffect, useState } from "react";
import { api, type Bug, type Conversation, type ConversationDetail, type Status, type Target } from "./api";
import { BugPanel } from "./components/BugPanel";
import { ChatView } from "./components/ChatView";
import { Sidebar } from "./components/Sidebar";
import { TargetDialog } from "./components/TargetDialog";

// State lives here and flows down as props. There are only three things to keep:
// the lists (targets, chats), the open chat, and its bugs. That's small enough that
// React's own useState is clearer than adding a state library.
export function App() {
  const [status, setStatus] = useState<Status | null>(null);
  const [targets, setTargets] = useState<Target[]>([]);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(() => idFromHash());
  const [detail, setDetail] = useState<ConversationDetail | null>(null);
  const [bugs, setBugs] = useState<Bug[]>([]);
  const [editing, setEditing] = useState<Target | null | undefined>(undefined); // undefined = closed
  const [image, setImage] = useState<string | null>(null);
  const [bugsOpen, setBugsOpen] = useState(false); // only matters on narrow screens
  const [error, setError] = useState("");

  const loadLists = useCallback(async () => {
    try {
      const [s, t, c] = await Promise.all([api.status(), api.targets(), api.conversations()]);
      setStatus(s);
      setTargets(t);
      setConversations(c);
      setError("");
    } catch (e) {
      setStatus(null);
      setError(`Can't reach the qa-agent server: ${(e as Error).message}. Is \`python -m qa_agent serve\` running?`);
    }
  }, []);

  const loadChat = useCallback(async (id: number) => {
    try {
      const [d, b] = await Promise.all([api.conversation(id), api.bugs(id)]);
      setDetail(d);
      setBugs(b);
    } catch {
      setDetail(null);
      setSelectedId(null);
    }
  }, []);

  const loadBugs = useCallback(async (id: number) => {
    // Called on every live step, so a single failed refresh must not throw an
    // unhandled rejection; the next step refreshes the bug list anyway.
    try {
      setBugs(await api.bugs(id));
    } catch {
      /* transient: skip this refresh */
    }
  }, []);

  useEffect(() => {
    loadLists();
  }, [loadLists]);

  useEffect(() => {
    // The open chat goes in the URL (#chat-12), so a refresh or a bookmark keeps it.
    history.replaceState(null, "", selectedId ? `#chat-${selectedId}` : location.pathname);
    if (selectedId) loadChat(selectedId);
    else setDetail(null);
  }, [selectedId, loadChat]);

  async function newChat(targetId: number) {
    const c = await api.createConversation(targetId);
    await loadLists();
    setSelectedId(c.id);
  }

  function reloadChat() {
    if (selectedId) loadChat(selectedId);
    loadLists();
  }

  return (
    <div className={bugsOpen ? "app bugs-open" : "app"}>
      <Sidebar
        status={status}
        targets={targets}
        conversations={conversations}
        selectedId={selectedId}
        onSelect={setSelectedId}
        onNewChat={newChat}
        onEditTarget={setEditing}
      />

      {error && <div className="banner" role="alert">{error} <button className="btn small" onClick={loadLists}>Retry</button></div>}

      {detail ? (
        <>
          <ChatView
            key={detail.conversation.id}
            detail={detail}
            targets={targets}
            engines={status?.engines ?? null}
            bugCount={bugs.filter((b) => b.source === "agent" && b.intended_id === null).length}
            onReload={reloadChat}
            onActivity={() => loadBugs(detail.conversation.id)}
            onDeleted={() => { setSelectedId(null); loadLists(); }}
            onEditTarget={() => setEditing(detail.target)}
            onToggleBugs={() => setBugsOpen(!bugsOpen)}
            onOpenImage={setImage}
          />
          <BugPanel
            conversationId={detail.conversation.id}
            targetId={detail.target.id}
            bugs={bugs}
            onBugChanged={(changed) => { setBugs((prev) => prev.map((b) => (b.id === changed.id ? changed : b))); loadLists(); }}
            onReloadBugs={() => { loadBugs(detail.conversation.id); loadLists(); }}
            onCleared={() => { setBugs([]); loadLists(); }}
            onOpenImage={setImage}
            onClose={() => setBugsOpen(false)}
          />
        </>
      ) : (
        <Welcome hasTargets={targets.length > 0} onAddTarget={() => setEditing(null)} />
      )}

      {editing !== undefined && (
        <TargetDialog
          target={editing}
          onClose={() => { setEditing(undefined); loadLists(); if (selectedId) loadChat(selectedId); }}
          onSaved={async (t) => {
            setEditing(undefined);
            await loadLists();
            if (editing === null) await newChat(t.id); // a new site: start a chat for it right away
            else if (selectedId) loadChat(selectedId);
          }}
        />
      )}

      {image && (
        <button className="lightbox" onClick={() => setImage(null)} aria-label="Close screenshot">
          <img src={image} alt="Screenshot" />
        </button>
      )}
    </div>
  );
}

function Welcome({ hasTargets, onAddTarget }: { hasTargets: boolean; onAddTarget: () => void }) {
  return (
    <main className="welcome">
      <h1>Test a web app by describing what to check</h1>
      <ol>
        <li><b>Add a site</b> with its start URL and the rules the agent must follow.</li>
        <li><b>Log in once</b> if it needs a login. You solve the CAPTCHA; the agent reuses the session.</li>
        <li><b>Start a chat</b>: ask it to explore an area, or paste a written test case.</li>
        <li><b>Watch it work</b>: each step streams in with a screenshot, and bugs collect in the bug log.</li>
      </ol>
      {!hasTargets && <button className="btn primary" onClick={onAddTarget}>Add your first site</button>}
      {hasTargets && <p className="muted">Pick a chat on the left, or start a new one.</p>}
    </main>
  );
}

function idFromHash(): number | null {
  const m = /^#chat-(\d+)$/.exec(location.hash);
  return m ? Number(m[1]) : null;
}
