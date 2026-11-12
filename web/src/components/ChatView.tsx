import { Fragment, useEffect, useRef, useState } from "react";
import { api, type ConversationDetail, type Engine, type RunMode, type Status, type Target } from "../api";
import { RunCard } from "./RunCard";

const QUEUE_POLL_MS = 3000;
const MAX_CASES_PER_MESSAGE = 12; // same limit as the server (splitter.MAX_CASES): more is refused with a message

interface Props {
  detail: ConversationDetail;
  targets: Target[];
  engines: Status["engines"] | null; // null until the server has answered
  bugCount: number;
  onReload: () => void;        // reload this chat (messages, runs)
  onActivity: () => void;      // live step/bug: refresh the bug log
  onDeleted: () => void;
  onEditTarget: () => void;
  onToggleBugs: () => void;
  onOpenImage: (url: string) => void;
}

const TEST_CASE_TEMPLATE = `# Title of the test
url: (optional, defaults to the target's URL)

## Steps
1.

## Expected
- `;

export function ChatView(props: Props) {
  const { detail } = props;
  const { conversation, target, messages, runs } = detail;
  const scroller = useRef<HTMLDivElement>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);

  // Follow the conversation as it grows, unless the user scrolled up to read.
  const nearBottom = () => {
    const el = scroller.current;
    return !el || el.scrollHeight - el.scrollTop - el.clientHeight < 160;
  };
  const toBottom = () => { scroller.current?.scrollTo({ top: scroller.current.scrollHeight }); };
  // Block body on both, so neither ever returns a value: React calls an effect's
  // return as its cleanup, and would crash if that value isn't a function. (Browser
  // extensions can make scrollTo return a non-undefined value.)
  // A new message scrolls down only if you were already at the bottom, or it is yours (you just
  // sent or re-ran something). Otherwise the agent's reply, e.g. after Cancel, would pull you away
  // from the step you were reading. `stuck` is measured on scroll, before the new message grows the page.
  const stuck = useRef(true);
  const lastConversation = useRef(conversation.id);
  useEffect(() => {
    const switched = lastConversation.current !== conversation.id;
    lastConversation.current = conversation.id;
    if (switched || stuck.current || messages[messages.length - 1]?.role === "user") toBottom();
  }, [conversation.id, messages.length]);

  const runsById = new Map(runs.map((r) => [r.id, r]));

  // An agent reply is shown right under its own run's card, not at the end of the chat. With a list of
  // cases queued, the replies would otherwise arrive in finishing order, far from the card they belong to.
  const askedRuns = new Set(messages.filter((m) => m.role === "user" && m.run_id).map((m) => m.run_id));
  const isReply = (m: { role: string; run_id: number | null }) => m.role === "agent" && m.run_id != null && askedRuns.has(m.run_id);
  const replyOf = new Map(messages.filter(isReply).map((m) => [m.run_id, m]));

  // Queued runs hold no live stream (see RunCard), so while any is waiting, check back every
  // few seconds: that is how its card learns that it has started or was cancelled.
  const waiting = runs.some((r) => r.status === "queued");
  useEffect(() => {
    if (!waiting) return;
    const timer = setInterval(props.onReload, QUEUE_POLL_MS);
    return () => clearInterval(timer);
  }, [waiting, conversation.id]);

  async function remove() {
    await api.deleteConversation(conversation.id);
    props.onDeleted();
  }

  async function changeTarget(targetId: number) {
    if (targetId === target.id) return;
    await api.setConversationTarget(conversation.id, targetId);
    props.onReload();
  }

  return (
    <main className="chat">
      <header className="chat-head">
        <div className="chat-title">
          <h1>{conversation.title}</h1>
          <button className="target-link" onClick={props.onEditTarget} title="Edit target">
            {target.name} · <span className="muted">{target.base_url}</span>
            <span className={target.logged_in ? "login-dot on" : "login-dot"}>
              {target.logged_in ? "session saved" : "no saved login"}
            </span>
          </button>
        </div>
        <div className="chat-actions">
          <button className="btn small ghost bugs-toggle" onClick={props.onToggleBugs}>
            Bugs ({props.bugCount})
          </button>
          {props.targets.length > 0 && (
            <label className="env-select">
              <span>Env</span>
              <select
                value={target.id}
                onChange={(e) => changeTarget(Number(e.target.value))}
                aria-label="Target environment"
                title="Change which site the next message runs against"
              >
                {props.targets.map((t) => (
                  <option key={t.id} value={t.id}>{t.name}</option>
                ))}
              </select>
            </label>
          )}
          {confirmDelete ? (
            <>
              <button className="btn small danger" onClick={remove}>Delete chat and its screenshots</button>
              <button className="btn small ghost" onClick={() => setConfirmDelete(false)}>Keep</button>
            </>
          ) : (
            <button className="btn small ghost" onClick={() => setConfirmDelete(true)}>Delete</button>
          )}
        </div>
      </header>

      <div className="messages" ref={scroller} onScroll={() => { stuck.current = nearBottom(); }}>
        {messages.length === 0 && (
          <div className="empty-chat">
            <h2>What should the agent test on {target.name}?</h2>
            <p><b>Explore</b>: name an area and the rules, e.g. "The invoices page. Creating test invoices is allowed; don't pay or refund."</p>
            <p><b>Test case</b>: write steps and expected results; each expected result becomes a check with evidence.</p>
          </div>
        )}
        {messages.filter((m) => !isReply(m)).map((m) => {
          const run = m.role === "user" && m.run_id ? runsById.get(m.run_id) : undefined;
          const reply = run ? replyOf.get(run.id) : undefined;
          return (
            <Fragment key={m.id}>
              <div className={`msg ${m.role}`}>
                <div className="bubble"><RichText text={m.content} /></div>
                <time>{new Date(m.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</time>
              </div>
              {run && (
                <RunCard
                  run={run}
                  environment={target.name}
                  onOpenImage={props.onOpenImage}
                  onActivity={() => {
                    const follow = nearBottom();
                    props.onActivity();
                    if (follow) requestAnimationFrame(toBottom);
                  }}
                  onFinished={props.onReload}
                />
              )}
              {reply && (
                <div className="msg agent">
                  <div className="bubble"><RichText text={reply.content} /></div>
                  <time>{new Date(reply.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</time>
                </div>
              )}
            </Fragment>
          );
        })}
      </div>

      {!target.logged_in && <LoginBar targetId={target.id} onLoggedIn={props.onReload} />}
      <Composer
        conversationId={conversation.id}
        engines={props.engines}
        onSent={props.onReload}
      />
    </main>
  );
}

/** Shown while the site has no saved login: without one, the agent stops at the login page. */
function LoginBar({ targetId, onLoggedIn }: { targetId: number; onLoggedIn: () => void }) {
  const [waiting, setWaiting] = useState(false);
  const [error, setError] = useState("");

  async function login() {
    setWaiting(true);
    setError("");
    try {
      await api.login(targetId);
      onLoggedIn();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setWaiting(false);
    }
  }

  return (
    <div className="login-bar" role="status">
      <p>
        {waiting
          ? "A browser window is open on your computer. Log in there (CAPTCHA included); this updates when you're past the login page."
          : error || "This site has no saved login, so the agent will stop at the login page. You log in once; the agent never sees your password."}
      </p>
      <button className="btn small primary" onClick={login} disabled={waiting}>
        {waiting ? "Waiting for login…" : "Log in now"}
      </button>
    </div>
  );
}

const SHOW_BROWSER_KEY = "qa-agent.showBrowser";
const MAX_STEPS_KEY = "qa-agent.maxSteps";
const ENGINE_KEY = "qa-agent.engine";
const CLAUDE_MODEL_KEY = "qa-agent.claudeModel";
const ENGINE_NAMES: Record<Engine, string> = { openrouter: "Our model", claude_code: "Claude Code" };
const FALLBACK_CLAUDE_MODELS = ["sonnet", "opus", "haiku"];

function readEngine(): Engine {
  try {
    return localStorage.getItem(ENGINE_KEY) === "claude_code" ? "claude_code" : "openrouter";
  } catch {
    return "openrouter";
  }
}

function readClaudeModel(): string {
  try {
    return localStorage.getItem(CLAUDE_MODEL_KEY) ?? "sonnet";
  } catch {
    return "sonnet";
  }
}

function readShowBrowser(): boolean {
  try {
    return localStorage.getItem(SHOW_BROWSER_KEY) !== "false"; // on unless switched off before
  } catch {
    return true;
  }
}

function readMaxSteps(): string {
  try {
    return localStorage.getItem(MAX_STEPS_KEY) ?? ""; // blank = use the server's default (40)
  } catch {
    return "";
  }
}

function Composer({ conversationId, engines, onSent }: { conversationId: number; engines: Status["engines"] | null; onSent: () => void }) {
  const [mode, setMode] = useState<RunMode>("explore");
  const [chosenEngine, setChosenEngine] = useState<Engine>(readEngine);
  const [claudeModel, setClaudeModel] = useState(readClaudeModel);
  // Until the server answers, behave as before (our model). A remembered choice that is not usable on this
  // computer falls back to the other engine, if that one works, so the box is never stuck on a dead choice.
  const usable = (e: Engine) => (engines ? engines[e].available : e === "openrouter");
  const other: Engine = chosenEngine === "openrouter" ? "claude_code" : "openrouter";
  const engine: Engine = usable(chosenEngine) || !usable(other) ? chosenEngine : other;
  const blocked = !usable(engine);
  const claudeModels = engines?.claude_code.models ?? FALLBACK_CLAUDE_MODELS;
  const [showBrowser, setShowBrowser] = useState(readShowBrowser);
  const [maxSteps, setMaxSteps] = useState(readMaxSteps);
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");

  async function send() {
    if (!text.trim() || sending) return;
    setSending(true);
    setError("");
    try {
      const steps = maxSteps.trim() === "" ? undefined : Number(maxSteps);
      await api.send(conversationId, text, mode, showBrowser, steps, engine, engine === "claude_code" ? claudeModel : undefined);
      setText("");
      onSent();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSending(false);
    }
  }

  function onKeyDown(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    // Test cases are multi-line, so there Enter makes a new line and Ctrl/⌘+Enter sends.
    const sendKey = mode === "explore" ? e.key === "Enter" && !e.shiftKey : e.key === "Enter" && (e.metaKey || e.ctrlKey);
    if (sendKey) {
      e.preventDefault();
      send();
    }
  }

  return (
    <form className="composer" onSubmit={(e) => { e.preventDefault(); send(); }}>
      {blocked && engines && (
        <p className="warn">
          {ENGINE_NAMES[engine]} is not available: {engines[engine].reason}{" "}
          {usable(other)
            ? `Choose ${ENGINE_NAMES[other]} above instead.`
            : "You can also connect Claude Code, Claude Desktop or Cursor to qa-agent from outside and let them run the test " +
              "(see \"Use it from Claude Code, Claude Desktop or Cursor\" in the README). Their runs appear here afterwards."}
        </p>
      )}
      {error && <p className="warn" role="alert">{error}</p>}
      <div className="composer-row">
        <div className="segmented" role="radiogroup" aria-label="Mode">
          {(["explore", "run"] as const).map((m) => (
            <button key={m} type="button" role="radio" aria-checked={mode === m}
              className={mode === m ? "on" : ""} onClick={() => setMode(m)}>
              {m === "explore" ? "Explore" : "Test case"}
            </button>
          ))}
        </div>
        <div className="segmented" role="radiogroup" aria-label="Who does the thinking">
          {(["openrouter", "claude_code"] as const).map((e) => (
            <button key={e} type="button" role="radio" aria-checked={engine === e}
              className={engine === e ? "on" : ""} onClick={() => {
                setChosenEngine(e);
                try { localStorage.setItem(ENGINE_KEY, e); } catch { /* private mode */ }
              }}
              title={usable(e) ? undefined : engines?.[e].reason}>
              {ENGINE_NAMES[e]}
            </button>
          ))}
        </div>
        {engine === "claude_code" && (
          <select aria-label="Claude model" value={claudeModel} onChange={(e) => {
            setClaudeModel(e.target.value);
            try { localStorage.setItem(CLAUDE_MODEL_KEY, e.target.value); } catch { /* private mode */ }
          }}>
            {claudeModels.map((m) => <option key={m} value={m}>{m.charAt(0).toUpperCase() + m.slice(1)}</option>)}
          </select>
        )}
        <label className="switch" title="Open a visible Chrome window for this run, so you can watch the agent">
          <input
            id="show-browser"
            type="checkbox"
            checked={showBrowser}
            onChange={(e) => {
              setShowBrowser(e.target.checked);
              try { localStorage.setItem(SHOW_BROWSER_KEY, String(e.target.checked)); } catch { /* private mode */ }
            }}
          />
          Show browser
        </label>
        <label className="steps-field" title="How many steps the agent may take. Each step is one model call, so more steps cost more time and tokens. Leave blank for the default (40).">
          Max steps
          <input
            id="max-steps"
            type="number"
            min={1}
            max={200}
            placeholder="40"
            value={maxSteps}
            onChange={(e) => {
              setMaxSteps(e.target.value);
              try { localStorage.setItem(MAX_STEPS_KEY, e.target.value); } catch { /* private mode */ }
            }}
          />
        </label>
        {mode === "run" && !text && (
          <button type="button" className="btn small ghost" onClick={() => setText(TEST_CASE_TEMPLATE)}>Insert template</button>
        )}
      </div>
      <div className="composer-row">
        <textarea
          id="composer-text"
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={onKeyDown}
          rows={mode === "run" ? 8 : 3}
          placeholder={mode === "explore"
            ? "What should the agent explore? Add any rules: what it may create, what it must not touch."
            : "Write the test case: steps and expected results."}
        />
        <button className="btn primary" type="submit" disabled={!text.trim() || sending || blocked}>
          {sending ? "Sending…" : "Send"}
        </button>
      </div>
      <p className="hint">
        {engine === "claude_code"
          ? "Runs with your Claude login on this computer (Claude Code). No Pause for these runs, and a pasted list of test cases is not split: send one case per message. "
          : ""}
        {mode === "explore"
          ? "Enter to send · Shift+Enter for a new line"
          : `Ctrl/⌘ + Enter to send · a pasted list is split into one run per test case: up to ${MAX_CASES_PER_MESSAGE} per message, more is rejected`}
      </p>
    </form>
  );
}

/** Plain text with **bold** and line breaks; nothing else is interpreted, so no HTML can be injected. */
function RichText({ text }: { text: string }) {
  return (
    <>
      {text.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
        part.startsWith("**") && part.endsWith("**") ? <strong key={i}>{part.slice(2, -2)}</strong> : <Fragment key={i}>{part}</Fragment>,
      )}
    </>
  );
}
