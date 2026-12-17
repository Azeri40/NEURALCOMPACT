import { AnimatePresence, motion } from 'motion/react';
import { Magnet, Play, RotateCcw } from 'lucide-react';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Renderer } from './renderer';
import { GateKeeperRound, ROUND_SECONDS, type Phase, type RoundResult } from './rules';

interface Hud {
  phase: Phase;
  score: number;
  combo: number;
  timeLeft: number;
  countdown: number;
  efficiency: number;
  collected: number;
  captured: number;
}

function snapshot(r: GateKeeperRound): Hud {
  return {
    phase: r.phase,
    score: r.score,
    combo: r.combo,
    timeLeft: r.timeLeft,
    countdown: r.countdown,
    efficiency: r.efficiency,
    collected: r.collected,
    captured: r.captured,
  };
}

const ease = [0.22, 1, 0.36, 1] as const;

/*
 * Both variants size themselves to their container: pass positioning and size through
 * `className` (e.g. "relative h-[600px]" or "absolute inset-0").
 */

/** Decorative, non-interactive version for embedding (autopilot only). */
export function GateKeeperAmbient({ className = '' }: { className?: string }) {
  return <GateKeeperCanvas ambient className={className} />;
}

export function GateKeeper({
  onFinish,
  resultFooter,
  best,
  className = '',
}: {
  onFinish?: (result: RoundResult) => void;
  /** Rendered under the results card, e.g. save-to-leaderboard status. */
  resultFooter?: ReactNode;
  best?: number;
  className?: string;
}) {
  return <GateKeeperCanvas onFinish={onFinish} resultFooter={resultFooter} best={best} className={className} />;
}

function GateKeeperCanvas({
  ambient = false,
  onFinish,
  resultFooter,
  best,
  className,
}: {
  ambient?: boolean;
  onFinish?: (result: RoundResult) => void;
  resultFooter?: ReactNode;
  best?: number;
  className?: string;
}) {
  const wrapRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const roundRef = useRef<GateKeeperRound | null>(null);
  const pointerInside = useRef(false);
  const onFinishRef = useRef(onFinish);
  onFinishRef.current = onFinish;

  const [hud, setHud] = useState<Hud | null>(null);
  const [polarity, setPolarity] = useState<1 | -1>(1);

  useEffect(() => {
    const wrap = wrapRef.current!;
    const canvas = canvasRef.current!;
    const { width, height } = wrap.getBoundingClientRect();
    const round = new GateKeeperRound(width || 800, height || 480);
    const renderer = new Renderer(canvas);
    renderer.resize(width || 800, height || 480);
    roundRef.current = round;
    setHud(snapshot(round));

    let raf = 0;
    let last = 0;
    let visible = true;
    let hudClock = 0;

    const frame = (now: number) => {
      raf = 0;
      const dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      const { events, finished } = round.update(dt);
      renderer.emit(events);
      renderer.draw(round, dt, { field: true, compact: ambient });
      hudClock += dt;
      if (!ambient && (hudClock > 0.1 || finished)) {
        hudClock = 0;
        setHud(snapshot(round));
      }
      if (finished) onFinishRef.current?.(round.result());
      if (visible && !document.hidden) raf = requestAnimationFrame(frame);
    };
    const resume = () => {
      if (raf || !visible || document.hidden) return;
      last = performance.now();
      raf = requestAnimationFrame(frame);
    };

    const resizeObserver = new ResizeObserver(([entry]) => {
      const { width: w, height: h } = entry.contentRect;
      if (w < 10 || h < 10) return;
      round.sim.resize(w, h);
      renderer.resize(w, h);
    });
    resizeObserver.observe(wrap);
    const viewObserver = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      resume();
    });
    viewObserver.observe(wrap);
    document.addEventListener('visibilitychange', resume);
    resume();

    return () => {
      cancelAnimationFrame(raf);
      resizeObserver.disconnect();
      viewObserver.disconnect();
      document.removeEventListener('visibilitychange', resume);
      roundRef.current = null;
    };
  }, [ambient]);

  // Space flips gate polarity while the player is hovering or in a round.
  useEffect(() => {
    if (ambient) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.code !== 'Space' || e.repeat) return;
      const round = roundRef.current;
      const target = e.target as HTMLElement;
      if (!round || /INPUT|TEXTAREA|BUTTON/.test(target.tagName)) return;
      if (!pointerInside.current && round.phase !== 'playing') return;
      e.preventDefault();
      flip();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  const flip = () => {
    const next = (roundRef.current?.sim.gate.polarity ?? 1) > 0 ? -1 : 1;
    roundRef.current?.setPolarity(next);
    setPolarity(next);
  };

  const local = (e: React.PointerEvent) => {
    const rect = canvasRef.current!.getBoundingClientRect();
    return [e.clientX - rect.left, e.clientY - rect.top] as const;
  };

  const handlers = ambient
    ? {}
    : {
        onPointerEnter: (e: React.PointerEvent) => {
          if (e.pointerType !== 'mouse') return;
          pointerInside.current = true;
          const round = roundRef.current!;
          round.manual = true;
          round.steer(...local(e), true);
        },
        onPointerMove: (e: React.PointerEvent) => {
          const round = roundRef.current!;
          const touching = e.pointerType !== 'mouse' && e.buttons > 0;
          if (e.pointerType === 'mouse' || touching) round.steer(...local(e), true);
        },
        onPointerDown: (e: React.PointerEvent) => {
          if (e.pointerType === 'mouse') return;
          const round = roundRef.current!;
          round.manual = true;
          round.steer(...local(e), true);
        },
        onPointerUp: (e: React.PointerEvent) => {
          if (e.pointerType === 'mouse') return;
          const round = roundRef.current!;
          round.sim.gate.active = false;
          round.manual = round.phase !== 'attract';
        },
        onPointerLeave: (e: React.PointerEvent) => {
          if (e.pointerType !== 'mouse') return;
          pointerInside.current = false;
          const round = roundRef.current!;
          round.sim.gate.active = false;
          round.manual = round.phase !== 'attract';
        },
        onContextMenu: (e: React.MouseEvent) => {
          e.preventDefault();
          flip();
        },
      };

  const start = () => {
    const round = roundRef.current;
    if (!round) return;
    round.start();
    round.manual = true;
    round.sim.gate.active = pointerInside.current;
    setHud(snapshot(round));
  };

  const live = hud && (hud.phase === 'playing' || hud.phase === 'countdown');

  return (
    <div
      ref={wrapRef}
      className={'overflow-hidden bg-[#141414] text-white select-none ' + className}
      style={{ touchAction: live ? 'none' : 'pan-y' }}
      {...handlers}
    >
      <canvas ref={canvasRef} className="absolute inset-0 h-full w-full" style={{ cursor: ambient ? 'default' : 'none' }} aria-hidden="true" />
      {!ambient && hud && (
        <>
          <HudBar hud={hud} polarity={polarity} onFlip={flip} best={best} />
          <AnimatePresence>
            {hud.phase === 'attract' && <StartCard key="start" onStart={start} />}
            {hud.phase === 'countdown' && (
              <motion.div
                key={`c${Math.ceil(hud.countdown)}`}
                className="pointer-events-none absolute inset-0 grid place-items-center text-[120px] font-semibold tracking-[-0.06em] text-lime"
                initial={{ opacity: 0, scale: 1.6 }}
                animate={{ opacity: 1, scale: 1 }}
                exit={{ opacity: 0, scale: 0.7 }}
                transition={{ duration: 0.35, ease }}
              >
                {Math.max(1, Math.ceil(hud.countdown))}
              </motion.div>
            )}
            {hud.phase === 'over' && <ResultCard key="over" hud={hud} onAgain={start} footer={resultFooter} />}
          </AnimatePresence>
        </>
      )}
      <p className="sr-only" role="status">
        {hud?.phase === 'over' ? `Round over. Score ${hud.score}.` : ''}
      </p>
    </div>
  );
}

function HudBar({ hud, polarity, onFlip, best }: { hud: Hud; polarity: 1 | -1; onFlip: () => void; best?: number }) {
  const playing = hud.phase === 'playing' || hud.phase === 'countdown';
  const progress = hud.timeLeft / ROUND_SECONDS;
  return (
    <div className="pointer-events-none absolute inset-x-0 top-0 flex items-start justify-between gap-3 p-4 sm:p-5">
      <div className="flex items-center gap-3">
        <div className="rounded-2xl border border-white/10 bg-[#141414]/85 px-4 py-2.5">
          <p className="text-[10px] font-semibold uppercase tracking-[0.18em] text-white/45">Score</p>
          <p className="font-mono text-2xl font-semibold tabular-nums">{hud.score.toLocaleString()}</p>
        </div>
        <AnimatePresence>
          {playing && hud.combo > 1 && (
            <motion.span
              key={hud.combo}
              className="rounded-full bg-lime px-3 py-1 font-mono text-sm font-bold text-ink"
              initial={{ scale: 1.5, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ opacity: 0 }}
            >
              ×{hud.combo}
            </motion.span>
          )}
        </AnimatePresence>
      </div>

      {playing && (
        <div className="hidden min-w-[180px] flex-1 flex-col items-center gap-2 pt-2 sm:flex">
          <p className="font-mono text-sm tabular-nums text-white/70">{Math.ceil(hud.timeLeft)}s</p>
          <div className="h-1 w-full max-w-[260px] overflow-hidden rounded-full bg-white/10">
            <div className="h-full rounded-full bg-lime transition-[width] duration-100" style={{ width: `${progress * 100}%` }} />
          </div>
        </div>
      )}

      <div className="flex items-center gap-2">
        {playing ? (
          <div className="rounded-2xl border border-white/10 bg-[#141414]/85 px-4 py-2.5 text-right">
            <p className="text-[10px] font-semibold uppercase tracking-[0.18em] text-white/45">Efficiency</p>
            <p className="font-mono text-2xl font-semibold tabular-nums">{Math.round(hud.efficiency * 100)}%</p>
          </div>
        ) : (
          best !== undefined && (
            <div className="rounded-2xl border border-white/10 bg-[#141414]/85 px-4 py-2.5 text-right">
              <p className="text-[10px] font-semibold uppercase tracking-[0.18em] text-white/45">Your best</p>
              <p className="font-mono text-2xl font-semibold tabular-nums">{best.toLocaleString()}</p>
            </div>
          )
        )}
        <button
          onClick={onFlip}
          className={
            'pointer-events-auto grid h-[60px] w-[60px] place-items-center rounded-2xl border transition-colors ' +
            (polarity > 0 ? 'border-lime/40 bg-lime/15 text-lime' : 'border-[#FF8A5B]/50 bg-[#FF8A5B]/15 text-[#FF8A5B]')
          }
          aria-label={`Gate polarity: ${polarity > 0 ? 'attract' : 'repel'}. Press to flip.`}
          title="Flip gate polarity (Space / right-click)"
        >
          <Magnet size={20} className={'transition-transform duration-300 ' + (polarity < 0 ? 'rotate-180' : '')} />
          <span className="-mt-2 font-mono text-[10px] font-bold">{polarity > 0 ? '+V' : '−V'}</span>
        </button>
      </div>
    </div>
  );
}

function StartCard({ onStart }: { onStart: () => void }) {
  return (
    <motion.div
      className="pointer-events-none absolute inset-0 flex items-end justify-center p-4 sm:items-center"
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0, scale: 0.96 }}
      transition={{ duration: 0.4, ease }}
    >
      <div className="pointer-events-auto max-w-md rounded-[28px] border border-white/10 bg-[#141414]/80 p-6 text-center backdrop-blur-xl sm:p-8">
        <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-white/45">Physics Lab · 60 second round</p>
        <h3 className="mt-3 text-4xl font-semibold tracking-[-0.04em]">Gate Keeper</h3>
        <p className="mt-3 text-sm leading-relaxed text-white/60">
          Your cursor is the gate electrode. Herd electrons from the <span className="text-lime">source</span> into the{' '}
          <span className="text-lime">drain</span> and dodge the charged <span className="text-sun">traps</span>. Chain collections for combos.
        </p>
        <div className="mt-5 flex flex-wrap justify-center gap-2 text-[11px] font-semibold text-white/55">
          <span className="rounded-full border border-white/10 px-3 py-1">Move · steer</span>
          <span className="rounded-full border border-white/10 px-3 py-1">Space / right-click · flip polarity</span>
          <span className="rounded-full border border-white/10 px-3 py-1">Touch · drag</span>
        </div>
        <button onClick={onStart} className="btn-lime mt-6">
          <Play size={16} /> Start round
        </button>
      </div>
    </motion.div>
  );
}

function ResultCard({ hud, onAgain, footer }: { hud: Hud; onAgain: () => void; footer?: ReactNode }) {
  const stats = [
    ['Collected', hud.collected],
    ['Trapped', hud.captured],
    ['Efficiency', `${Math.round(hud.efficiency * 100)}%`],
  ] as const;
  return (
    <motion.div
      className="absolute inset-0 grid place-items-center bg-black/30 p-4 backdrop-blur-[2px]"
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      transition={{ duration: 0.4 }}
    >
      <motion.div
        className="w-full max-w-md rounded-[28px] bg-canvas p-6 text-ink sm:p-8"
        initial={{ y: 30, scale: 0.96 }}
        animate={{ y: 0, scale: 1 }}
        transition={{ duration: 0.6, ease }}
      >
        <p className="eyebrow">Round complete</p>
        <p className="display mt-3 font-mono text-[64px] tabular-nums">{hud.score.toLocaleString()}</p>
        <div className="mt-5 grid grid-cols-3 gap-px overflow-hidden rounded-2xl border border-line bg-line">
          {stats.map(([label, value]) => (
            <div key={label} className="bg-white px-3 py-3">
              <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-mute">{label}</p>
              <p className="mt-1 font-mono text-lg font-semibold">{value}</p>
            </div>
          ))}
        </div>
        {footer && <div className="mt-5">{footer}</div>}
        <button onClick={onAgain} className="btn-ink mt-6 w-full">
          <RotateCcw size={16} /> Play again
        </button>
      </motion.div>
    </motion.div>
  );
}
