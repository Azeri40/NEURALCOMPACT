import { useLocation } from 'react-router-dom';
import {
  Paperclip,
  AlertTriangle,
  ArrowUp,
  Check,
  Copy,
  Database,
  FileText,
  FlaskConical,
  Loader2,
  RotateCcw,
  ShieldCheck,
  Square,
  Wrench,
  X,
} from 'lucide-react';
import { lazy, memo, Suspense, useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent } from 'react';
import { shortRun } from '../lib/format';
import type { ToolEvent } from './api';
import { FiziAvatar } from './FiziAvatar';
// Markdown, KaTeX and highlight.js load only when the first answer is shown.
const Markdown = lazy(() => import('./Markdown').then((m) => ({ default: m.Markdown })));
import { useFizi, type UiMessage } from './store';

const TOOL_LABEL: Record<string, string> = {
  retrain_notebook: 'Training notebook',
  list_experiments: 'Listing experiments',
  get_experiment_results: 'Reading results',
  get_training_progress: 'Reading training log',
  compare_experiments: 'Comparing runs',
  list_device_templates: 'Listing device templates',
  get_device_template: 'Reading device template',
  agent: 'CompactAI agent',
};

function ToolRow({ t }: { t: ToolEvent }) {
  const running = t.status === 'running';
  const failed = t.status === 'error';
  return (
    <li className="flex min-w-0 items-center gap-2 text-[12px]">
      {running ? (
        <Loader2 size={12} className="shrink-0 animate-spin text-sky-600" />
      ) : failed ? (
        <X size={12} className="shrink-0 text-red-600" />
      ) : (
        <Check size={12} className="shrink-0 text-[#5f8a00]" />
      )}
      <span className="shrink-0 text-mute">{TOOL_LABEL[t.name] ?? t.name}</span>
      {t.summary && <span className="truncate font-mono text-[11px] text-mute/80">{t.summary}</span>}
      {t.duration_ms !== undefined && (
        <span className="ml-auto shrink-0 font-mono text-[10.5px] text-mute/80">
          {Math.round(t.duration_ms)} ms
        </span>
      )}
    </li>
  );
}

const TRUST: Record<string, { label: string; cls: string; icon: typeof Check }> = {
  grounded: { label: 'Numbers match platform data', cls: 'text-[#5f8a00]', icon: ShieldCheck },
  no_numbers: { label: '', cls: '', icon: Check },
  contains_unverified_numbers: {
    label: 'Includes numbers not taken from platform data',
    cls: 'text-amber-600',
    icon: AlertTriangle,
  },
};

function Provenance({ m }: { m: UiMessage }) {
  const runIds = m.meta.run_ids ?? [];
  const trust = m.meta.answer_trust ? TRUST[m.meta.answer_trust] : undefined;
  // Only the passages the answer actually cites.
  const cited = (m.meta.sources ?? []).filter((s) => m.content.includes(`[${s.ref}]`));
  if (!runIds.length && !trust?.label && !m.meta.model && !cited.length) return null;
  return (
    <div className="mt-2.5 flex flex-wrap items-center gap-x-3 gap-y-1.5 text-[11.5px]">
      {cited.map((s) => (
        <span
          key={s.ref}
          className="inline-flex max-w-full items-center gap-1 rounded-md border border-line bg-white px-1.5 py-0.5 text-[11px] text-mute"
          title={[s.path, s.locator, s.section].filter(Boolean).join(' · ')}
        >
          <FileText size={10} className="shrink-0" />
          <span className="font-mono text-ink">{s.ref}</span>
          <span className="truncate">
            {s.path}
            {s.locator ? ` · ${s.locator}` : ''}
          </span>
        </span>
      ))}
      {runIds.slice(0, 6).map((id) => (
        <span
          key={id}
          className="inline-flex items-center gap-1 rounded-md border border-line bg-white px-1.5 py-0.5 font-mono text-[11px] text-mute"
          title={id.startsWith('_') ? `${id} (development fixture)` : id}
        >
          {id.startsWith('_') ? <FlaskConical size={10} className="text-amber-600" /> : <Database size={10} />}
          {shortRun(id)}
        </span>
      ))}
      {trust?.label && (
        <span className={'inline-flex items-center gap-1 ' + trust.cls}>
          <trust.icon size={11} /> {trust.label}
        </span>
      )}
      {m.meta.model && <span className="font-mono text-[10.5px] text-mute/80">{m.meta.model}</span>}
    </div>
  );
}

const AssistantMessage = memo(function AssistantMessage({
  m,
  last,
  compact,
}: {
  m: UiMessage;
  last: boolean;
  compact: boolean;
}) {
  const { retry, streaming } = useFizi();
  const [copied, setCopied] = useState(false);
  const waiting = m.streaming && !m.content;
  return (
    <div className="group flex gap-3">
      {!compact && (
        <div className="mt-0.5 shrink-0">
          <FiziAvatar
            size={28}
            mood={m.streaming ? 'thinking' : m.error ? 'error' : 'idle'}
            animate={m.streaming}
          />
        </div>
      )}
      <div className="min-w-0 flex-1">
        {m.tools.length > 0 && (
          <ul className="mb-2.5 space-y-1 rounded-lg border border-line bg-canvas px-2.5 py-2">
            <li className="mb-1 flex items-center gap-1.5 text-[11px] font-medium text-mute/80">
              <Wrench size={11} /> Tools
            </li>
            {m.tools.map((t) => (
              <ToolRow key={t.id} t={t} />
            ))}
          </ul>
        )}
        {waiting && (
          <p className="inline-flex items-center gap-2 text-[13px] text-mute">
            <span className="inline-flex gap-1">
              <span className="fizi-dot fizi-dot-1 h-1.5 w-1.5 rounded-full bg-[#C5F432]" />
              <span className="fizi-dot fizi-dot-2 h-1.5 w-1.5 rounded-full bg-[#C5F432]" />
              <span className="fizi-dot fizi-dot-3 h-1.5 w-1.5 rounded-full bg-[#C5F432]" />
            </span>
            {m.phase === 'tool' ? 'Using tools' : m.thinking ? 'Reasoning' : 'Thinking'}
          </p>
        )}
        {m.content && (
          <Suspense fallback={<p className="text-[14.5px] leading-[1.7] whitespace-pre-wrap">{m.content}</p>}>
            <Markdown text={m.content} />
          </Suspense>
        )}
        {m.error && (
          <p className="mt-2 inline-flex items-center gap-2 rounded-lg border border-red-200 bg-red-50 px-2.5 py-1.5 text-[12.5px] text-red-600">
            <AlertTriangle size={13} /> {m.error}
          </p>
        )}
        {m.meta.stopped && !m.error && <p className="mt-1.5 text-[11.5px] text-mute/80">Stopped</p>}
        {!m.streaming && <Provenance m={m} />}
        {!m.streaming && (m.content || m.error) && (
          <div className="mt-1.5 flex items-center gap-0.5 opacity-60 transition-opacity group-hover:opacity-100">
            {m.content && (
              <button
                className="fizi-icon h-7 w-7"
                onClick={() => {
                  void navigator.clipboard?.writeText(m.content);
                  setCopied(true);
                  window.setTimeout(() => setCopied(false), 1200);
                }}
                aria-label="Copy response"
                title="Copy"
              >
                {copied ? <Check size={13} /> : <Copy size={13} />}
              </button>
            )}
            {last && (
              <button
                className="fizi-icon h-7 w-7"
                onClick={retry}
                disabled={streaming}
                aria-label="Retry"
                title="Retry"
              >
                <RotateCcw size={13} />
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
});

function UserMessage({ m }: { m: UiMessage }) {
  return (
    <div className="flex justify-end">
      <p className="max-w-[85%] rounded-2xl rounded-br-md bg-[#f1f1ec] px-3.5 py-2 text-[14px] leading-relaxed whitespace-pre-wrap text-ink">
        {m.content}
      </p>
    </div>
  );
}

export function MessageList({ compact = false }: { compact?: boolean }) {
  const { messages } = useFizi();
  const end = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLDivElement>(null);
  const stick = useRef(true);

  useEffect(() => {
    const el = box.current?.parentElement;
    if (!el) return;
    const on = () => {
      stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
    };
    el.addEventListener('scroll', on, { passive: true });
    return () => el.removeEventListener('scroll', on);
  }, []);

  useLayoutEffect(() => {
    if (stick.current) end.current?.scrollIntoView({ block: 'end' });
  }, [messages]);

  return (
    <div ref={box} className={compact ? 'space-y-4' : 'space-y-6'}>
      {messages.map((m, i) =>
        m.role === 'user' ? (
          <UserMessage key={m.id} m={m} />
        ) : (
          <AssistantMessage key={m.id} m={m} last={i === messages.length - 1} compact={compact} />
        ),
      )}
      <div ref={end} />
    </div>
  );
}

export function Composer({
  compact = false,
  autoFocus = false,
  placeholder = 'Ask Fizi…',
  onSent,
}: {
  compact?: boolean;
  autoFocus?: boolean;
  placeholder?: string;
  onSent?: () => void;
}) {
  const { send, stop, streaming, status } = useFizi();
  const location = useLocation();
  const [text, setText] = useState(() =>
    !compact && typeof location.state?.cellPrompt === 'string'
      ? String(location.state.cellPrompt).slice(0, 4000)
      : '',
  );
  const [files, setFiles] = useState<File[]>([]);
  const [warning, warn] = useState('');
  const device = new URLSearchParams(window.location.search).get('device') || undefined;
  const ready = !!text.trim() || files.length > 0;
  const ref = useRef<HTMLTextAreaElement>(null);
  const disabled = status !== null && !status.available;

  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, compact ? 120 : 220)}px`;
  }, [text, compact]);

  useEffect(() => {
    if (autoFocus) ref.current?.focus();
  }, [autoFocus]);

  const submit = () => {
    if (!ready || streaming || disabled) return;
    const note = files.length ? '\nAttached · ' + files.map((f) => f.name.slice(0, 100)).join(', ') : '';
    void send((text.trim() || 'Retrain and show the new benchmarks.') + note, files, device);
    setFiles([]);
    warn('');
    setText('');
    onSent?.();
  };
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      submit();
    }
  };

  return (
    <>
      <div className="mb-2 flex flex-wrap items-center gap-2 text-xs">
        <label className="flex cursor-pointer items-center gap-1.5 rounded-full border border-line bg-white px-3 py-2 font-semibold hover:bg-lime-soft">
          <Paperclip size={14} />
          Attach CSV / TXT
          <input
            type="file"
            className="sr-only"
            multiple
            accept=".csv,.txt"
            disabled={streaming}
            onChange={(e) => {
              const next = Array.from(e.target.files ?? []);
              e.target.value = '';
              const problem =
                next.length > 2 ||
                next.some((f) => !/\.(csv|txt)$/i.test(f.name)) ||
                next.reduce((sum, f) => sum + f.size, 0) > 12000000;
              warn(problem ? 'Select up to two CSV or TXT files, 12 MB total.' : '');
              setFiles(problem ? [] : next);
            }}
          />
        </label>
        {device && (
          <a href="/fizi" className="rounded-full bg-lime-soft px-3 py-2">
            {device} ×
          </a>
        )}
        {files.map((f, i) => (
          <button
            className="max-w-full truncate rounded-full bg-sun-pale px-3 py-2"
            key={i}
            onClick={() => setFiles(files.filter((x) => x !== f))}
          >
            {f.name} ×
          </button>
        ))}
        <span className="text-mute">
          {warning || (files.length ? 'Send to retrain on these data.' : 'Attach a template sweep to retrain.')}
        </span>
      </div>
      <div
        className={
          'flex items-end gap-2 rounded-xl border border-line bg-white p-1.5 pl-3 transition-colors focus-within:border-[#A8E000] ' +
          (disabled ? 'opacity-60' : '')
        }
      >
        <textarea
          ref={ref}
          rows={1}
          value={text}
          onChange={(e) => setText(e.target.value.slice(0, 4000))}
          onKeyDown={onKey}
          placeholder={disabled ? 'Fizi is unavailable' : placeholder}
          disabled={disabled}
          aria-label="Message Fizi"
          className="max-h-[220px] min-h-[36px] flex-1 resize-none bg-transparent py-2 text-[14px] leading-relaxed text-ink outline-none placeholder:text-mute/70"
        />
        {streaming ? (
          <button
            onClick={stop}
            className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-[#f1f1ec] text-ink transition-colors hover:bg-[#e7e7e1]"
            aria-label="Stop generating"
            title="Stop"
          >
            <Square size={13} fill="currentColor" />
          </button>
        ) : (
          <button
            onClick={submit}
            disabled={!ready || disabled}
            className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-[#C5F432] text-ink transition-all hover:bg-[#A8E000] disabled:bg-[#f1f1ec] disabled:text-mute/60"
            aria-label="Send"
            title="Send"
          >
            <ArrowUp size={16} strokeWidth={2.5} />
          </button>
        )}
      </div>
    </>
  );
}

export const SUGGESTIONS = [
  'What test scores did the latest ReRAM run produce?',
  'What does the GAA-FET TCAD dataset contain?',
  'How is the PiGRU FeRAM model structured?',
  'Explain DIBL and how it is extracted from I–V curves',
];

export function UnavailableNotice({ compact = false }: { compact?: boolean }) {
  const { status, statusError, refreshStatus } = useFizi();
  if (statusError)
    return (
      <div
        className={
          'flex items-center gap-2 rounded-lg border border-line bg-white px-3 py-2 text-[12.5px] text-mute ' +
          (compact ? '' : 'mx-auto max-w-xl')
        }
      >
        <AlertTriangle size={13} className="text-amber-600" /> Backend offline
        <button
          className="ml-auto font-semibold text-ink underline decoration-[#A8E000] decoration-2 underline-offset-2"
          onClick={refreshStatus}
        >
          Retry
        </button>
      </div>
    );
  if (!status || status.available) return null;
  return (
    <div
      className={
        'rounded-lg border border-line bg-white px-3 py-2.5 text-[12.5px] ' + (compact ? '' : 'mx-auto max-w-xl')
      }
    >
      <p className="flex items-center gap-2 font-medium text-ink">
        <AlertTriangle size={13} className="text-amber-600" /> Fizi is not connected to a language model
      </p>
      <p className="mt-1 text-mute">{status.detail ?? 'No provider configured.'}</p>
    </div>
  );
}
