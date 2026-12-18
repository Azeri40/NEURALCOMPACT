import { api, apiBase, authHeaders } from '../api/client';

export interface FiziStatus {
  available: boolean;
  provider: string;
  model: string | null;
  detail: string | null;
  tools: boolean;
}

export interface Conversation {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  message_count: number;
}

export interface ToolEvent {
  id: string;
  name: string;
  arguments?: Record<string, unknown>;
  status: 'running' | 'ok' | 'error' | string;
  summary?: string;
  run_ids?: string[];
  duration_ms?: number;
}

export interface MessageMeta {
  provider?: string;
  model?: string;
  tools?: ToolEvent[];
  run_ids?: string[];
  answer_trust?: string;
  grounding?: { ungrounded: string[]; numbers_in_answer: number };
  stopped?: boolean;
  error?: string;
  /** Materials passages given to the model, cited in the answer as [S1], [S2]… */
  sources?: MaterialSource[];
  deep?: boolean;
}

export interface MaterialSource {
  ref: string;
  path: string;
  title?: string;
  section?: string;
  locator?: string;
  kind?: string;
  device?: string;
}

export interface StoredMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  meta: MessageMeta;
  created_at: string;
}

export const fiziApi = {
  status: () => api<FiziStatus>('/api/fizi/status'),
  list: () => api<Conversation[]>('/api/fizi/conversations'),
  create: () => api<Conversation>('/api/fizi/conversations', { method: 'POST', json: {} }),
  get: (id: string) =>
    api<{ conversation: Conversation; messages: StoredMessage[] }>(`/api/fizi/conversations/${id}`),
  remove: (id: string) => api<unknown>(`/api/fizi/conversations/${id}`, { method: 'DELETE' }),
};

export type StreamEvent =
  | { event: 'meta'; data: { conversation_id: string; provider: string; model: string | null } }
  | { event: 'status'; data: { phase: 'thinking' | 'tool' | 'writing'; tool?: string } }
  | { event: 'thinking'; data: { text: string } }
  | { event: 'tool'; data: ToolEvent }
  | { event: 'delta'; data: { text: string } }
  | { event: 'promote'; data: { text: string } }
  | { event: 'done'; data: MessageMeta & { message_id: string; content: string } }
  | { event: 'error'; data: { code: string; message: string } };

/** Parses a Server-Sent Events byte stream (event:/data: blocks separated by a blank line). */
export function createSseParser(onEvent: (name: string, data: string) => void) {
  let buffer = '';
  return (chunk: string) => {
    buffer += chunk.replace(/\r\n?/g, '\n');
    let idx: number;
    while ((idx = buffer.indexOf('\n\n')) >= 0) {
      const block = buffer.slice(0, idx);
      buffer = buffer.slice(idx + 2);
      let name = 'message';
      const data: string[] = [];
      for (const line of block.split('\n')) {
        if (line.startsWith(':')) continue;
        const colon = line.indexOf(':');
        const field = colon < 0 ? line : line.slice(0, colon);
        let value = colon < 0 ? '' : line.slice(colon + 1);
        if (value.startsWith(' ')) value = value.slice(1);
        if (field === 'event') name = value;
        else if (field === 'data') data.push(value);
      }
      if (data.length) onEvent(name, data.join('\n'));
    }
  };
}

/** POSTs a message and streams Fizi's answer. Resolves when the stream ends. */
export async function streamMessage(
  conversationId: string,
  content: string,
  regenerate: boolean,
  onEvent: (e: StreamEvent) => void,
  signal: AbortSignal,
  files: File[] = [],
  device?: string,
) {
  const res = await fetch(`${apiBase}/api/fizi/conversations/${conversationId}/messages`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream', ...authHeaders() },
    body: JSON.stringify({
      content,
      regenerate,
      device,
      files: await Promise.all(files.map(async (f) => ({ name: f.name, data: await f.text() }))),
    }),
    signal,
  });
  if (!res.ok || !res.body) {
    let message =
      res.status === 429 ? 'Too many messages. Please wait a moment.' : `Fizi is unavailable (${res.status}).`;
    try {
      const body = await res.json();
      message = body?.error?.message ?? body?.message ?? message;
    } catch {
      /* not JSON */
    }
    onEvent({ event: 'error', data: { code: String(res.status), message } });
    return;
  }
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  const parse = createSseParser((name, data) => {
    try {
      onEvent({ event: name, data: JSON.parse(data) } as StreamEvent);
    } catch {
      /* ignore malformed event */
    }
  });
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    parse(value);
  }
}
