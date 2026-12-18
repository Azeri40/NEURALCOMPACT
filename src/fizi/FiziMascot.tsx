import { AnimatePresence, motion, useReducedMotion } from 'motion/react';
import { ChevronDown, Maximize2, Minus, Plus, X } from 'lucide-react';
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { useLocalStorage } from '../lib/hooks';
import { Composer, MessageList, SUGGESTIONS, UnavailableNotice } from './Chat';
import { FiziAvatar } from './FiziAvatar';
import { useFizi } from './store';

export type MascotMode = 'shown' | 'minimized' | 'hidden';

const MascotCtx = createContext<{ mode: MascotMode; setMode: (m: MascotMode) => void } | null>(null);

export function MascotProvider({ children }: { children: ReactNode }) {
  const [mode, setMode] = useLocalStorage<MascotMode>('compactai.mascot', 'shown');
  return <MascotCtx.Provider value={{ mode, setMode }}>{children}</MascotCtx.Provider>;
}

export function useMascot() {
  const v = useContext(MascotCtx);
  if (!v) throw new Error('useMascot must be used inside MascotProvider');
  return v;
}

interface Star {
  id: number;
  x: number;
  y: number;
  size: number;
  color: string;
  delay: number;
}

let starSeq = 0;

/** A burst of lime stars that spread outward and fade. Rendered relative to its parent. */
export function useStarBurst() {
  const [stars, setStars] = useState<Star[]>([]);
  const reduce = useReducedMotion();
  const burst = useCallback(
    (count = 12, radius = 70) => {
      if (reduce) return;
      const fresh: Star[] = Array.from({ length: count }, (_, i) => {
        const a = (i / count) * Math.PI * 2 + (Math.random() - 0.5) * 0.4;
        const d = radius * (0.75 + Math.random() * 0.5);
        return {
          id: ++starSeq,
          x: Math.cos(a) * d,
          y: Math.sin(a) * d,
          size: 10 + Math.random() * 10,
          color: i % 3 === 0 ? '#F2FFC4' : i % 3 === 1 ? '#C5F432' : '#A8E000',
          delay: Math.random() * 60,
        };
      });
      setStars((s) => [...s, ...fresh]);
      const ids = new Set(fresh.map((f) => f.id));
      window.setTimeout(() => setStars((s) => s.filter((x) => !ids.has(x.id))), 1000);
    },
    [reduce],
  );
  const layer = (
    <span className="pointer-events-none absolute inset-0" aria-hidden>
      {stars.map((s) => (
        <span
          key={s.id}
          className="fizi-star"
          style={{ color: s.color, fontSize: s.size, animationDelay: `${s.delay}ms`, ['--x' as string]: `${s.x}px`, ['--y' as string]: `${s.y}px` }}
        >
          ✦
        </span>
      ))}
    </span>
  );
  return { burst, layer, count: stars.length };
}

/** Tracks the pointer relative to an element, as an offset in [-1, 1]. */
export function useLook(ref: React.RefObject<HTMLElement | null>, enabled = true) {
  const [look, setLook] = useState({ x: 0, y: 0 });
  useEffect(() => {
    if (!enabled) return;
    let frame = 0;
    const on = (e: PointerEvent) => {
      if (frame) return;
      frame = requestAnimationFrame(() => {
        frame = 0;
        const el = ref.current;
        if (!el) return;
        const r = el.getBoundingClientRect();
        const dx = (e.clientX - (r.left + r.width / 2)) / 260;
        const dy = (e.clientY - (r.top + r.height / 2)) / 260;
        setLook({ x: Math.max(-1, Math.min(1, dx)), y: Math.max(-1, Math.min(1, dy)) });
      });
    };
    window.addEventListener('pointermove', on, { passive: true });
    return () => {
      window.removeEventListener('pointermove', on);
      cancelAnimationFrame(frame);
    };
  }, [ref, enabled]);
  return look;
}

function MiniPanel({ onClose }: { onClose: () => void }) {
  const { messages, newConversation, status, send } = useFizi();
  const scroller = useRef<HTMLDivElement>(null);
  return (
    <motion.div
      initial={{ opacity: 0, y: 12, scale: 0.97 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      exit={{ opacity: 0, y: 12, scale: 0.97 }}
      transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}
      style={{ transformOrigin: 'bottom right' }}
      className="fixed right-4 bottom-[92px] z-[70] flex h-[min(560px,calc(100svh-120px))] w-[min(400px,calc(100vw-32px))] flex-col overflow-hidden rounded-2xl border border-line bg-white shadow-[0_24px_60px_-24px_rgba(0,0,0,0.28)]"
      role="dialog"
      aria-label="Fizi chat"
    >
      <header className="flex items-center gap-2 border-b border-line px-3 py-2.5">
        <span className={'h-2 w-2 rounded-full ' + (status?.available ? 'bg-[#C5F432]' : 'bg-silver')} aria-hidden />
        <span className="text-[13px] font-semibold">Fizi</span>
        {status?.model && <span className="truncate font-mono text-[10.5px] text-mute/80">{status.model}</span>}
        <div className="ml-auto flex items-center">
          <button className="fizi-icon h-7 w-7" onClick={newConversation} aria-label="New conversation" title="New conversation">
            <Plus size={14} />
          </button>
          <Link to="/fizi" className="fizi-icon h-7 w-7" aria-label="Open Fizi AI" title="Open Fizi AI" onClick={onClose}>
            <Maximize2 size={13} />
          </Link>
          <button className="fizi-icon h-7 w-7" onClick={onClose} aria-label="Close" title="Close">
            <ChevronDown size={15} />
          </button>
        </div>
      </header>
      <div ref={scroller} className="flex-1 overflow-y-auto px-3.5 py-4">
        {messages.length === 0 ? (
          <div className="flex h-full flex-col justify-end gap-2">
            <UnavailableNotice compact />
            <p className="mb-1 text-[14px] font-medium text-ink">Hi, I'm Fizi. What are we exploring today?</p>
            {status?.available &&
              SUGGESTIONS.slice(0, 3).map((s) => (
                <button key={s} onClick={() => void send(s)} className="rounded-lg border border-line px-3 py-2 text-left text-[12.5px] text-mute transition-colors hover:border-[#A8E000] hover:text-ink">
                  {s}
                </button>
              ))}
          </div>
        ) : (
          <MessageList compact />
        )}
      </div>
      <div className="border-t border-line p-2.5">
        <Composer compact autoFocus />
      </div>
    </motion.div>
  );
}

/** The floating Fizi: bottom-right, reacts to the cursor, bursts into stars when clicked, opens a mini chat. */
export function FiziMascot() {
  const { mode, setMode } = useMascot();
  const { mood, streaming } = useFizi();
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const reduce = useReducedMotion();
  const [open, setOpen] = useState(false);
  const [hover, setHover] = useState(false);
  const [happy, setHappy] = useState(false);
  const [bouncing, setBouncing] = useState(false);
  const btn = useRef<HTMLButtonElement>(null);
  const look = useLook(btn, mode === 'shown' && !reduce);
  const { burst, layer } = useStarBurst();
  const prevMood = useRef(mood);

  // Small celebration when an answer completes.
  useEffect(() => {
    if (prevMood.current !== 'success' && mood === 'success') burst(8, 52);
    prevMood.current = mood;
  }, [mood, burst]);

  useEffect(() => setOpen(false), [pathname]);

  // The full chat page and the game have their own space; the floating Fizi steps aside there.
  if (mode === 'hidden' || pathname.startsWith('/fizi') || pathname.startsWith('/lab')) return null;

  if (mode === 'minimized')
    return (
      <button
        onClick={() => setMode('shown')}
        className="fixed right-4 bottom-4 z-[70] flex items-center gap-2 rounded-full border border-line bg-white py-1 pr-3 pl-1 text-[12px] font-semibold text-mute shadow-[0_8px_24px_-10px_rgba(0,0,0,0.25)] transition-colors hover:text-ink"
        aria-label="Show Fizi"
      >
        <FiziAvatar size={26} mood={streaming ? 'thinking' : mood} animate={false} />
        Fizi
      </button>
    );

  const onClick = () => {
    burst();
    setHappy(true);
    setBouncing(false);
    requestAnimationFrame(() => setBouncing(true));
    window.setTimeout(() => setHappy(false), 900);
    setOpen((o) => !o);
  };

  return (
    <>
      <AnimatePresence>{open && <MiniPanel onClose={() => setOpen(false)} />}</AnimatePresence>
      <div className="group fixed right-4 bottom-4 z-[71]" onMouseEnter={() => setHover(true)} onMouseLeave={() => setHover(false)}>
        <div className="absolute -top-2 -left-2 flex gap-1 opacity-0 transition-opacity group-focus-within:opacity-100 group-hover:opacity-100">
          <button
            onClick={() => {
              setOpen(false);
              setMode('minimized');
            }}
            className="grid h-5 w-5 place-items-center rounded-full border border-line bg-white text-mute hover:text-ink"
            aria-label="Minimize Fizi"
            title="Minimize"
          >
            <Minus size={11} />
          </button>
          <button
            onClick={() => {
              setOpen(false);
              setMode('hidden');
            }}
            className="grid h-5 w-5 place-items-center rounded-full border border-line bg-white text-mute hover:text-ink"
            aria-label="Hide Fizi (show again from Ctrl K)"
            title="Hide (show again from Ctrl K)"
          >
            <X size={11} />
          </button>
        </div>
        <button
          ref={btn}
          onClick={onClick}
          onDoubleClick={() => navigate('/fizi')}
          aria-label={open ? 'Close Fizi chat' : 'Open Fizi chat'}
          aria-expanded={open}
          className={
            'relative grid h-[68px] w-[68px] place-items-center rounded-full border bg-white backdrop-blur transition-all duration-300 ' +
            (hover || open ? 'fizi-glow border-[#A8E000]/70' : 'border-line')
          }
        >
          {layer}
          <span className={'block ' + (reduce ? '' : 'fizi-float')}>
            <span className={'block ' + (bouncing ? 'fizi-bounce' : '')} onAnimationEnd={() => setBouncing(false)}>
              <FiziAvatar size={58} mood={streaming ? 'thinking' : mood} look={hover || open ? look : { x: look.x * 0.4, y: look.y * 0.4 }} happy={happy} animate={!reduce} />
            </span>
          </span>
        </button>
      </div>
    </>
  );
}
