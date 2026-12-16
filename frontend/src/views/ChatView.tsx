import { useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import {
  AlertCircle,
  Cable,
  Check,
  Copy,
  Loader2,
  MessageSquare,
  Play,
  Plus,
  RotateCcw,
  Send,
  Square,
  Trash2,
} from "lucide-react";
import { api, errorMessage, streamChatMessage } from "../api/client";
import { confirmAction } from "../lib/confirm";
import { toast } from "../lib/toast";
import type { ChatDetail, ChatMessage, Provider } from "../api/types";
import { navigate, routeHref } from "../hooks/useHashRoute";
import { useResource, type Resource } from "../hooks/useResource";
import { splitMessage } from "../lib/chat";
import { saveDraft } from "../lib/draft";
import { useKeptState } from "../lib/persist";
import { formatTokens, relativeTime } from "../lib/format";

const SUGGESTIONS = [
  "Explain what a git rebase does, with an example.",
  "Write a Python function that validates an email address.",
  "Help me plan the steps to add login to a FastAPI app.",
];
const COPIED_MS = 1500;
// Conversations seen this session: reopening one shows it at once while the
// server copy loads (also hands a just-created chat to its own address).
const chatCache = new Map<string, ChatDetail>();

type Props = { chatId: string | null; providers: Resource<Provider[]> };

export function ChatView({ chatId, providers }: Props) {
  const chats = useResource(api.listChats);
  const providerList = providers.data ?? [];

  if (providers.data && providerList.length === 0) {
    return (
      <div className="page">
        <div className="empty">
          <h1 className="empty__title">Connect a model to chat</h1>
          <p>Chats use the same AI providers as tasks.</p>
          <a className="btn btn--primary" href={routeHref.providers}>
            <Cable size={16} aria-hidden /> Connect a provider
          </a>
        </div>
      </div>
    );
  }

  return (
    <div className="chat">
      <nav className="chat__list" aria-label="Conversations">
        <a className="btn btn--primary chat__new" href={routeHref.chat()}>
          <Plus size={16} aria-hidden /> New chat
        </a>
        {chats.loading && !chats.data && <p className="working">Loading…</p>}
        {chats.data?.length === 0 && <p className="sidebar__empty">No conversations yet.</p>}
        <ul className="chat__items">
          {(chats.data ?? []).map((chat) => (
            <li key={chat.id}>
              <a
                className="chat__item"
                href={routeHref.chat(chat.id)}
                aria-current={chat.id === chatId ? "page" : undefined}
              >
                <MessageSquare size={14} aria-hidden />
                <span className="chat__item-title">{chat.title}</span>
                <span className="chat__item-time">{relativeTime(chat.updated_at)}</span>
              </a>
            </li>
          ))}
        </ul>
      </nav>
      <Conversation
        key={chatId ?? "new"}
        chatId={chatId}
        providers={providerList}
        onChanged={() => void chats.reload()}
      />
    </div>
  );
}

type Pending = { content: string; error: string | null };

function Conversation({
  chatId,
  providers,
  onChanged,
}: {
  chatId: string | null;
  providers: readonly Provider[];
  onChanged: () => void;
}) {
  const id = useId();
  // Cached conversations open at once; the server copy refreshes them.
  const [chat, setChat] = useState<ChatDetail | null>(() =>
    chatId ? (chatCache.get(chatId) ?? null) : null,
  );
  const [loadError, setLoadError] = useState<string | null>(null);
  // An unsent message stays when you leave and come back.
  const [draft, setDraft] = useKeptState(`chat.draft.${chatId ?? "new"}`, "");
  const [pending, setPending] = useState<Pending | null>(null);
  const [streamed, setStreamed] = useState("");
  const [newProviderId, setNewProviderId] = useState("");
  const endRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const isSending = pending !== null && pending.error === null;
  const providerId = chat?.provider_id ?? (newProviderId || providers[0]?.id || "");

  const remember = (detail: ChatDetail) => {
    chatCache.set(detail.id, detail);
    setChat(detail);
  };

  useEffect(() => {
    if (!chatId) return;
    let isCurrent = true;
    api
      .getChat(chatId)
      .then((detail) => {
        chatCache.set(detail.id, detail);
        if (isCurrent) setChat(detail);
      })
      .catch((err: unknown) => isCurrent && setLoadError(errorMessage(err)));
    return () => {
      isCurrent = false;
    };
  }, [chatId]);

  // Leaving the page stops a reply that is still being written (nothing is saved).
  useEffect(() => () => abortRef.current?.abort(), []);

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "end" });
  }, [chat?.messages.length, pending, streamed]);

  const send = async (content: string) => {
    const text = content.trim();
    if (!text || isSending) return;
    setPending({ content: text, error: null });
    setStreamed("");
    setDraft("");
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      // The first message creates the conversation.
      const target = chat ?? { ...(await api.createChat(providerId)), messages: [] };
      if (!chat) setChat(target);
      const { user, reply } = await streamChatMessage(target.id, text, {
        onDelta: (piece) => setStreamed((current) => current + piece),
        signal: controller.signal,
      });
      remember({ ...target, messages: [...target.messages, user, reply] });
      setPending(null);
      setStreamed("");
      onChanged();
      if (!chat) navigate(routeHref.chat(target.id));
    } catch (err) {
      const stopped = controller.signal.aborted;
      setPending({ content: text, error: stopped ? "Stopped. Nothing was saved." : errorMessage(err) });
      setStreamed("");
    } finally {
      abortRef.current = null;
    }
    inputRef.current?.focus();
  };

  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    void send(draft);
  };

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void send(draft);
    }
  };

  const switchModel = async (nextId: string) => {
    if (!chat) {
      setNewProviderId(nextId);
      return;
    }
    try {
      const updated = await api.updateChat(chat.id, { provider_id: nextId });
      setChat({ ...chat, ...updated });
    } catch (err) {
      setLoadError(errorMessage(err));
    }
  };

  const remove = async () => {
    if (!chat) return;
    const confirmed = await confirmAction({
      message: `Delete the conversation “${chat.title}”?`,
      confirmLabel: "Delete conversation",
      tone: "danger",
    });
    if (!confirmed) return;
    try {
      await api.deleteChat(chat.id);
      toast("Conversation deleted");
      onChanged();
      navigate(routeHref.chat());
    } catch (err) {
      setLoadError(errorMessage(err));
    }
  };

  if (chatId && !chat && !loadError) {
    return <p className="working chat__main">Loading conversation…</p>;
  }

  const messages = chat?.messages ?? [];
  const isEmpty = messages.length === 0 && !pending;

  return (
    <section className="chat__main" aria-labelledby={`${id}-title`}>
      <header className="chat__head">
        <h1 className="chat__title" id={`${id}-title`}>
          {chat?.title ?? "New chat"}
        </h1>
        <label className="visually-hidden" htmlFor={`${id}-model`}>
          Model
        </label>
        <select
          id={`${id}-model`}
          className="select chat__model"
          value={providerId}
          onChange={(e) => void switchModel(e.target.value)}
        >
          {providers.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name} · {p.model}
            </option>
          ))}
        </select>
        {chat && (
          <button
            type="button"
            className="icon-btn"
            aria-label="Delete conversation"
            onClick={() => void remove()}
          >
            <Trash2 size={16} aria-hidden />
          </button>
        )}
      </header>

      {loadError && (
        <div className="notice notice--error" role="alert">
          <AlertCircle size={16} aria-hidden /> {loadError}
        </div>
      )}

      <div className="chat__scroll">
        {isEmpty ? (
          <div className="chat__welcome">
            <MessageSquare size={28} aria-hidden />
            <h2 className="chat__welcome-title">Ask anything</h2>
            <p className="field__hint">
              Chats don't touch your files. When you want something done, make it a task.
            </p>
            <div className="examples">
              {SUGGESTIONS.map((text) => (
                <button key={text} type="button" className="chip" onClick={() => void send(text)}>
                  {text}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <ol className="chat__messages" aria-live="polite">
            {messages.map((message) => (
              <MessageBubble key={message.id} message={message} providerId={providerId} />
            ))}
            {pending && (
              <>
                <li className="msg msg--user">
                  <div className="msg__bubble">
                    <MessageBody text={pending.content} />
                  </div>
                </li>
                <li className="msg msg--assistant">
                  {pending.error ? (
                    <div className="notice notice--error" role="alert">
                      <AlertCircle size={16} aria-hidden /> {pending.error}
                      <button
                        type="button"
                        className="btn btn--ghost"
                        onClick={() => void send(pending.content)}
                      >
                        <RotateCcw size={14} aria-hidden /> Retry
                      </button>
                    </div>
                  ) : streamed ? (
                    <div className="msg__bubble msg__bubble--streaming" aria-busy="true">
                      <MessageBody text={streamed} />
                    </div>
                  ) : (
                    <p className="working" role="status">
                      <Loader2 size={15} className="spin" aria-hidden /> Thinking…
                    </p>
                  )}
                </li>
              </>
            )}
          </ol>
        )}
        <div ref={endRef} />
      </div>

      <form className="chat__composer" onSubmit={onSubmit}>
        <label className="visually-hidden" htmlFor={`${id}-input`}>
          Message
        </label>
        <textarea
          id={`${id}-input`}
          ref={inputRef}
          className="textarea chat__input"
          rows={1}
          value={draft}
          placeholder="Message… (Enter to send, Shift+Enter for a new line)"
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={onKeyDown}
          autoFocus
        />
        {isSending ? (
          <button
            type="button"
            className="btn chat__send"
            onClick={() => abortRef.current?.abort()}
            aria-label="Stop the reply"
            title="Stop"
          >
            <Square size={14} aria-hidden />
          </button>
        ) : (
          <button
            type="submit"
            className="btn btn--primary chat__send"
            disabled={!draft.trim() || !providerId}
            aria-label="Send message"
          >
            <Send size={16} aria-hidden />
          </button>
        )}
      </form>
    </section>
  );
}

function useCopy(): [boolean, (text: string) => Promise<void>] {
  const [copied, setCopied] = useState(false);
  const copy = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), COPIED_MS);
    } catch {
      setCopied(false);
    }
  };
  return [copied, copy];
}

function MessageBubble({ message, providerId }: { message: ChatMessage; providerId: string }) {
  const [copied, copy] = useCopy();
  const isUser = message.role === "user";

  const makeTask = () => {
    saveDraft({ task: message.content, mode: "single", providerId });
    navigate(routeHref.newTask);
  };

  return (
    <li className={isUser ? "msg msg--user" : "msg msg--assistant"}>
      <div className="msg__bubble">
        <MessageBody text={message.content} />
      </div>
      <div className="msg__actions">
        <button type="button" className="msg__action" onClick={() => void copy(message.content)}>
          {copied ? <Check size={13} aria-hidden /> : <Copy size={13} aria-hidden />}
          {copied ? "Copied" : "Copy"}
        </button>
        <button type="button" className="msg__action" onClick={makeTask}>
          <Play size={13} aria-hidden /> Make it a task
        </button>
        {!isUser && message.output_tokens > 0 && (
          <span className="msg__meta">
            {formatTokens(message.input_tokens + message.output_tokens)} tokens
          </span>
        )}
      </div>
    </li>
  );
}

/** Text with fenced code blocks and `inline code`; always rendered as text, never HTML. */
function MessageBody({ text }: { text: string }) {
  return (
    <>
      {splitMessage(text).map((part, index) =>
        part.kind === "code" ? (
          <CodeBlock key={index} code={part.text} language={part.language} />
        ) : (
          <p key={index} className="msg__text">
            {part.text.split(/(`[^`\n]+`)/g).map((chunk, i) =>
              chunk.length > 2 && chunk.startsWith("`") && chunk.endsWith("`") ? (
                <code key={i} className="msg__code">
                  {chunk.slice(1, -1)}
                </code>
              ) : (
                chunk
              ),
            )}
          </p>
        ),
      )}
    </>
  );
}

function CodeBlock({ code, language }: { code: string; language: string }) {
  const [copied, copy] = useCopy();
  return (
    <div className="msg__codeblock">
      <div className="msg__codehead">
        <span>{language || "code"}</span>
        <button type="button" className="msg__action" onClick={() => void copy(code)}>
          {copied ? <Check size={13} aria-hidden /> : <Copy size={13} aria-hidden />}
          {copied ? "Copied" : "Copy code"}
        </button>
      </div>
      <pre className="code-block">{code}</pre>
    </div>
  );
}
