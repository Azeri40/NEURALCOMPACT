import { MessageSquare, PanelLeftClose, PanelLeftOpen, Plus, Trash2 } from 'lucide-react';
import { useRef, useState } from 'react';
import { Composer, MessageList, SUGGESTIONS, UnavailableNotice } from '../fizi/Chat';
import { FiziAvatar } from '../fizi/FiziAvatar';
import { useLook, useStarBurst } from '../fizi/FiziMascot';
import { useFizi } from '../fizi/store';
import { fmtRelative } from '../lib/format';
import { useLocalStorage, useMediaQuery } from '../lib/hooks';

function History({ onPick }: { onPick?: () => void }) {
  const { conversations, activeId, open, remove, newConversation } = useFizi();
  return (
    <div className="flex h-full flex-col">
      <div className="p-2.5">
        <button
          className="btn-ghost w-full justify-start px-4 py-2.5 text-[13px]"
          onClick={() => {
            newConversation();
            onPick?.();
          }}
        >
          <Plus size={15} /> New conversation
        </button>
      </div>
      <ul className="flex-1 space-y-0.5 overflow-y-auto px-2.5 pb-3">
        {conversations.length === 0 && <li className="px-2 py-6 text-center text-[12px] text-mute/80">No conversations</li>}
        {conversations.map((c) => (
          <li key={c.id} className="group relative">
            <button
              onClick={() => {
                open(c.id);
                onPick?.();
              }}
              className={'w-full rounded-lg px-2.5 py-2 pr-8 text-left transition-colors ' + (c.id === activeId ? 'bg-[#f1f1ec] text-ink' : 'text-mute hover:bg-canvas hover:text-ink')}
            >
              <span className="block truncate text-[13px]">{c.title}</span>
              <span className="block text-[11px] text-mute/80">{fmtRelative(c.updated_at)}</span>
            </button>
            <button
              onClick={() => void remove(c.id)}
              className="fizi-icon absolute top-1/2 right-1 h-7 w-7 -translate-y-1/2 opacity-0 group-hover:opacity-100 focus-visible:opacity-100"
              aria-label={`Delete conversation ${c.title}`}
              title="Delete"
            >
              <Trash2 size={13} />
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

function EmptyState() {
  const { send, status } = useFizi();
  const ref = useRef<HTMLButtonElement>(null);
  const look = useLook(ref);
  const { burst, layer } = useStarBurst();
  const [happy, setHappy] = useState(false);
  return (
    <div className="mx-auto flex w-full max-w-2xl flex-1 flex-col items-center justify-center px-4 py-10">
      <button
        ref={ref}
        className="relative mb-5 rounded-full"
        onClick={() => {
          burst(14, 90);
          setHappy(true);
          window.setTimeout(() => setHappy(false), 900);
        }}
        aria-label="Fizi"
      >
        {layer}
        <span className="fizi-float block">
          <FiziAvatar size={120} look={look} happy={happy} mood={status && !status.available ? 'error' : 'idle'} />
        </span>
      </button>
      <h1 className="text-center text-[22px] font-semibold tracking-[-0.03em]">Hi, I'm Fizi. What are we exploring today?</h1>
      <div className="mt-6 w-full">
        <UnavailableNotice />
      </div>
      {status?.available && (
        <div className="mt-6 grid grid-cols-1 w-full gap-2 sm:grid-cols-2">
          {SUGGESTIONS.map((s) => (
            <button
              key={s}
              onClick={() => void send(s)}
              className="rounded-xl border border-line bg-white px-3.5 py-3 text-left text-[13px] text-mute transition-colors hover:border-[#A8E000] hover:bg-white hover:text-ink"
            >
              {s}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export default function FiziPage() {
  const { messages, conversations, activeId, status, loadingThread } = useFizi();
  const wide = useMediaQuery('(min-width: 1024px)');
  const [showHistory, setShowHistory] = useLocalStorage('compactai.fizi.history', true);
  const [drawer, setDrawer] = useState(false);
  const title = conversations.find((c) => c.id === activeId)?.title;
  const empty = messages.length === 0 && !loadingThread;

  return (
    <div className="flex h-[calc(100svh-72px)] border-t border-line bg-white min-h-0">
      {wide && showHistory && (
        <aside className="w-[260px] shrink-0 border-r border-line bg-canvas" aria-label="Conversations">
          <History />
        </aside>
      )}
      {!wide && drawer && (
        <>
          <div className="fixed inset-0 z-[60] bg-ink/30" onClick={() => setDrawer(false)} />
          <aside className="fixed inset-y-0 left-0 z-[61] w-[280px] border-r border-line bg-white pt-3" aria-label="Conversations">
            <History onPick={() => setDrawer(false)} />
          </aside>
        </>
      )}

      <section className="flex min-w-0 flex-1 flex-col">
        <div className="flex h-11 shrink-0 items-center gap-2 border-b border-line px-3">
          <button
            className="fizi-icon"
            onClick={() => (wide ? setShowHistory(!showHistory) : setDrawer(true))}
            aria-label={wide && showHistory ? 'Hide conversations' : 'Show conversations'}
            title="Conversations"
          >
            {wide && showHistory ? <PanelLeftClose size={16} /> : <PanelLeftOpen size={16} />}
          </button>
          <MessageSquare size={14} className="shrink-0 text-mute/80" />
          <span className="truncate text-[13px] font-medium">{title ?? 'New conversation'}</span>
          <span className="ml-auto inline-flex items-center gap-1.5 font-mono text-[11px] text-mute/80">
            <span className={'h-1.5 w-1.5 rounded-full ' + (status?.available ? 'bg-[#C5F432]' : 'bg-silver')} />
            {status ? (status.available ? status.model ?? status.provider : 'offline') : '…'}
          </span>
        </div>

        <div className="flex min-h-0 flex-1 flex-col overflow-y-auto">
          {empty ? (
            <EmptyState />
          ) : (
            <div className="mx-auto w-full max-w-3xl px-4 py-6 sm:px-6">
              {loadingThread && messages.length === 0 ? <p className="text-center text-[13px] text-mute">Loading…</p> : <MessageList />}
            </div>
          )}
        </div>

        <div className="shrink-0 px-4 pt-2 pb-4 sm:px-6">
          <div className="mx-auto max-w-3xl">
            <Composer autoFocus placeholder="Ask about devices, models, runs or physics…" />
            <p className="mt-1.5 text-center text-[11px] text-mute/80">Training runs stay on this computer. Check model answers against the recorded scores.</p>
          </div>
        </div>
      </section>
    </div>
  );
}
