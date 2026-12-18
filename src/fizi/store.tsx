import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import { ApiError } from '../api/client';
import { useAuth } from '../auth';
import {
  fiziApi,
  streamMessage,
  type Conversation,
  type FiziStatus,
  type MessageMeta,
  type StoredMessage,
  type ToolEvent,
} from './api';

export interface UiMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  thinking: string;
  tools: ToolEvent[];
  meta: MessageMeta;
  streaming: boolean;
  phase?: 'thinking' | 'tool' | 'writing';
  error?: string;
}

export type Mood = 'idle' | 'thinking' | 'success' | 'error';

interface FiziState {
  status: FiziStatus | null;
  statusError: ApiError | null;
  conversations: Conversation[];
  activeId: string | null;
  messages: UiMessage[];
  loadingThread: boolean;
  streaming: boolean;
  mood: Mood;
  refreshStatus: () => void;
  open: (id: string | null) => void;
  newConversation: () => void;
  send: (text: string, files?: File[], device?: string) => Promise<void>;
  stop: () => void;
  retry: () => void;
  remove: (id: string) => Promise<void>;
}

const Ctx = createContext<FiziState | null>(null);
const ACTIVE_KEY = 'compactai.fizi.active';

function fromStored(m: StoredMessage): UiMessage {
  return {
    id: m.id,
    role: m.role,
    content: m.content,
    thinking: '',
    tools: m.meta?.tools ?? [],
    meta: m.meta ?? {},
    streaming: false,
    error: m.meta?.error,
  };
}

let localSeq = 0;
const localId = (p: string) => `${p}-local-${++localSeq}`;

/** Fizi conversation state, shared by the Fizi AI page and the floating mascot panel. */
export function FiziProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const [status, setStatus] = useState<FiziStatus | null>(null);
  const [statusError, setStatusError] = useState<ApiError | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<string | null>(() => sessionStorage.getItem(ACTIVE_KEY));
  const [messages, setMessages] = useState<UiMessage[]>([]);
  const [loadingThread, setLoadingThread] = useState(false);
  const [streaming, setStreaming] = useState(false);
  const [mood, setMood] = useState<Mood>('idle');
  const abortRef = useRef<AbortController | null>(null);
  const moodTimer = useRef<number>(0);

  const flash = useCallback((m: Mood) => {
    window.clearTimeout(moodTimer.current);
    setMood(m);
    moodTimer.current = window.setTimeout(() => setMood('idle'), m === 'error' ? 4000 : 2200);
  }, []);

  const refreshStatus = useCallback(() => {
    fiziApi
      .status()
      .then((s) => {
        setStatus(s);
        setStatusError(null);
      })
      .catch((e) => setStatusError(e instanceof ApiError ? e : new ApiError(String(e), 0)));
  }, []);

  const refreshList = useCallback(() => {
    fiziApi
      .list()
      .then(setConversations)
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    refreshStatus();
    refreshList();
    const id = window.setInterval(refreshStatus, 60_000);
    return () => window.clearInterval(id);
  }, [refreshStatus, refreshList, user?.id]);

  useEffect(() => {
    if (activeId) sessionStorage.setItem(ACTIVE_KEY, activeId);
    else sessionStorage.removeItem(ACTIVE_KEY);
  }, [activeId]);

  // Load the thread when the active conversation changes (not while a stream is filling it).
  const skipLoad = useRef(false);
  useEffect(() => {
    if (!activeId) {
      setMessages([]);
      return;
    }
    if (skipLoad.current) {
      skipLoad.current = false;
      return;
    }
    let alive = true;
    setLoadingThread(true);
    fiziApi
      .get(activeId)
      .then((t) => alive && setMessages(t.messages.map(fromStored)))
      .catch(() => {
        if (!alive) return;
        setActiveId(null);
        setMessages([]);
      })
      .finally(() => alive && setLoadingThread(false));
    return () => {
      alive = false;
    };
  }, [activeId]);

  const patchLast = useCallback((fn: (m: UiMessage) => UiMessage) => {
    setMessages((ms) => {
      const i = ms.length - 1;
      if (i < 0 || ms[i]!.role !== 'assistant') return ms;
      const next = ms.slice();
      next[i] = fn(ms[i]!);
      return next;
    });
  }, []);

  const run = useCallback(
    async (conversationId: string, text: string, regenerate: boolean, files?: File[], device?: string) => {
      const ctrl = new AbortController();
      abortRef.current = ctrl;
      setStreaming(true);
      setMood('thinking');
      let failed = false;
      try {
        await streamMessage(
          conversationId,
          text,
          regenerate,
          (e) => {
            switch (e.event) {
              case 'status':
                patchLast((m) => ({ ...m, phase: e.data.phase }));
                break;
              case 'thinking':
                // Older servers sent reasoning text; it is never kept or shown.
                break;
              case 'tool':
                patchLast((m) => {
                  const i = m.tools.findIndex((t) => t.id === e.data.id);
                  const tools =
                    i < 0 ? [...m.tools, e.data] : m.tools.map((t, k) => (k === i ? { ...t, ...e.data } : t));
                  return { ...m, tools };
                });
                break;
              case 'delta':
                patchLast((m) => ({ ...m, content: m.content + e.data.text, phase: 'writing' }));
                break;
              case 'promote':
                patchLast((m) => ({ ...m, content: e.data.text, thinking: '' }));
                break;
              case 'done':
                patchLast((m) => ({
                  ...m,
                  id: e.data.message_id ?? m.id,
                  content: e.data.content ?? m.content,
                  meta: e.data,
                  tools: e.data.tools ?? m.tools,
                  streaming: false,
                  error: e.data.error,
                }));
                if (e.data.error) failed = true;
                break;
              case 'error':
                failed = true;
                patchLast((m) => ({ ...m, streaming: false, error: e.data.message }));
                break;
            }
          },
          ctrl.signal,
          files,
          device,
        );
      } catch (err) {
        if (!ctrl.signal.aborted) {
          failed = true;
          patchLast((m) => ({ ...m, error: 'Connection lost.' }));
        }
      } finally {
        const stopped = ctrl.signal.aborted;
        patchLast((m) => ({ ...m, streaming: false, meta: stopped ? { ...m.meta, stopped: true } : m.meta }));
        abortRef.current = null;
        setStreaming(false);
        if (stopped) setMood('idle');
        else flash(failed ? 'error' : 'success');
        refreshList();
      }
    },
    [patchLast, flash, refreshList],
  );

  const send = useCallback(
    async (raw: string, files?: File[], device?: string) => {
      const text = raw.trim();
      if (!text || streaming) return;
      let id = activeId;
      setMessages((ms) => [
        ...ms,
        { id: localId('u'), role: 'user', content: text, thinking: '', tools: [], meta: {}, streaming: false },
        {
          id: localId('a'),
          role: 'assistant',
          content: '',
          thinking: '',
          tools: [],
          meta: {},
          streaming: true,
          phase: 'thinking',
        },
      ]);
      if (!id) {
        try {
          const c = await fiziApi.create();
          id = c.id;
          skipLoad.current = true;
          setActiveId(c.id);
          setConversations((cs) => [c, ...cs]);
        } catch (e) {
          patchLast((m) => ({
            ...m,
            streaming: false,
            error: e instanceof ApiError ? e.message : 'Could not start a conversation.',
          }));
          flash('error');
          return;
        }
      }
      await run(id, text, false, files, device);
    },
    [activeId, streaming, run, patchLast, flash],
  );

  const retry = useCallback(() => {
    if (!activeId || streaming) return;
    const lastUser = [...messages].reverse().find((m) => m.role === 'user');
    if (!lastUser) return;
    setMessages((ms) => {
      const next = ms[ms.length - 1]?.role === 'assistant' ? ms.slice(0, -1) : ms.slice();
      return [
        ...next,
        {
          id: localId('a'),
          role: 'assistant',
          content: '',
          thinking: '',
          tools: [],
          meta: {},
          streaming: true,
          phase: 'thinking',
        },
      ];
    });
    void run(activeId, lastUser.content, true);
  }, [activeId, streaming, messages, run]);

  const stop = useCallback(() => abortRef.current?.abort(), []);

  const open = useCallback(
    (id: string | null) => {
      if (streaming) abortRef.current?.abort();
      setActiveId(id);
    },
    [streaming],
  );

  const newConversation = useCallback(() => open(null), [open]);

  const remove = useCallback(
    async (id: string) => {
      await fiziApi.remove(id).catch(() => undefined);
      setConversations((cs) => cs.filter((c) => c.id !== id));
      if (id === activeId) setActiveId(null);
    },
    [activeId],
  );

  const value = useMemo<FiziState>(
    () => ({
      status,
      statusError,
      conversations,
      activeId,
      messages,
      loadingThread,
      streaming,
      mood,
      refreshStatus,
      open,
      newConversation,
      send,
      stop,
      retry,
      remove,
    }),
    [
      status,
      statusError,
      conversations,
      activeId,
      messages,
      loadingThread,
      streaming,
      mood,
      refreshStatus,
      open,
      newConversation,
      send,
      stop,
      retry,
      remove,
    ],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useFizi() {
  const v = useContext(Ctx);
  if (!v) throw new Error('useFizi must be used inside FiziProvider');
  return v;
}
