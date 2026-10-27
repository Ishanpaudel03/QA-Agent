import { useState } from "react";
import type { Conversation, Status, Target } from "../api";

interface Props {
  status: Status | null;
  targets: Target[];
  conversations: Conversation[];
  selectedId: number | null;
  onSelect: (id: number) => void;
  onNewChat: (targetId: number) => void;
  onEditTarget: (target: Target | null) => void; // null = create a new one
}

export function Sidebar({ status, targets, conversations, selectedId, onSelect, onNewChat, onEditTarget }: Props) {
  const [picking, setPicking] = useState(false);

  function newChat() {
    if (targets.length === 0) onEditTarget(null);
    else if (targets.length === 1) onNewChat(targets[0]!.id);
    else setPicking(!picking);
  }

  return (
    <nav className="sidebar" aria-label="Chats and targets">
      <div className="brand">qa-agent</div>

      <button className="btn primary wide" onClick={newChat}>New chat</button>
      {picking && (
        <ul className="picker" aria-label="Choose a target">
          {targets.map((t) => (
            <li key={t.id}>
              <button onClick={() => { setPicking(false); onNewChat(t.id); }}>
                {t.name} <span className="muted">{hostOf(t.base_url)}</span>
              </button>
            </li>
          ))}
        </ul>
      )}

      <h2 className="side-label">Chats</h2>
      <ul className="chat-list">
        {conversations.length === 0 && <li className="muted small">No chats yet.</li>}
        {conversations.map((c) => (
          <li key={c.id}>
            <button className={c.id === selectedId ? "chat-item on" : "chat-item"} onClick={() => onSelect(c.id)}>
              <span className="chat-item-title">{c.title}</span>
              <span className="chat-item-meta">
                {c.target_name}
                {(c.bug_count ?? 0) > 0 && <span className="bug-badge">{c.bug_count} bug{c.bug_count === 1 ? "" : "s"}</span>}
              </span>
            </button>
          </li>
        ))}
      </ul>

      <h2 className="side-label">Targets</h2>
      <ul className="target-list">
        {targets.map((t) => (
          <li key={t.id}>
            <button className="target-item" onClick={() => onEditTarget(t)}>
              <span className={t.logged_in ? "dot on" : "dot"} title={t.logged_in ? "Login saved" : "No saved login"} />
              {t.name}
            </button>
          </li>
        ))}
        <li><button className="target-item add" onClick={() => onEditTarget(null)}>+ Add a site to test</button></li>
      </ul>

      <footer className="side-foot">
        {status ? (
          <>
            <span className="model">{status.model}</span>
            {!status.api_key_set && <span className="warn-text">API key missing</span>}
            {status.active_run !== null && <span>Running #{status.active_run}{status.queued > 0 && ` · ${status.queued} queued`}</span>}
          </>
        ) : (
          <span className="warn-text">Server not reachable</span>
        )}
      </footer>
    </nav>
  );
}

function hostOf(url: string): string {
  try {
    return new URL(url).host || "local file";
  } catch {
    return url;
  }
}
