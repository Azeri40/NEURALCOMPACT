import { motion, useScroll, useTransform } from 'motion/react';
import { ArrowRight, ArrowUp, ArrowUpRight } from 'lucide-react';
import { useRef, useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { devices, pipeline, type DeviceName } from '../data';
import { useLab, templates, label } from '../lab';
import { useFizi } from '../fizi/store';
import { useStudio } from '../state';
import { ImageReveal, Parallax, Reveal } from '../components/Motion';
import { FinFETView, HeroChip, NeuralView, RRAMView, WaferView } from '../three';
import { GateKeeperAmbient } from '../game/GateKeeper';

const ease = [0.22, 1, 0.36, 1] as const;

function Hero() {
  const ref = useRef<HTMLElement>(null);
  const { scrollYProgress } = useScroll({ target: ref, offset: ['start start', 'end start'] });
  const y = useTransform(scrollYProgress, [0, 1], [0, 120]);
  const words = ['Small devices.', 'Big intelligence.'];

  return (
    <section
      ref={ref}
      className="wrap relative grid items-center gap-6 pt-6 pb-16 lg:min-h-[calc(100svh-72px)] lg:grid-cols-12 lg:pb-10"
    >
      <div className="relative z-10 lg:col-span-6">
        <motion.p
          className="eyebrow flex items-center gap-3"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ duration: 0.8 }}
        >
          <span className="h-px w-8 bg-ink/30" /> Neural compact modeling
        </motion.p>
        <h1 className="display mt-6 text-[clamp(48px,6vw,96px)]">
          {words.map((w, i) => (
            <span key={w} className="block overflow-hidden pb-[0.16em] -mb-[0.1em]">
              <motion.span
                className={'block ' + (i === 1 ? 'text-ink' : 'text-ink/85')}
                initial={{ y: '105%' }}
                animate={{ y: 0 }}
                transition={{ duration: 1, ease, delay: 0.15 + i * 0.12 }}
              >
                {i === 1 ? (
                  <>
                    Big{' '}
                    <span className="relative inline-block">
                      intelligence.
                      <span className="absolute inset-x-0 bottom-[0.08em] -z-10 h-[0.28em] rounded-sm bg-lime" />
                    </span>
                  </>
                ) : (
                  w
                )}
              </motion.span>
            </span>
          ))}
        </h1>
        <motion.p
          className="mt-7 max-w-md text-lg leading-snug text-mute"
          initial={{ opacity: 0, y: 14 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.9, ease, delay: 0.45 }}
        >
          Train semiconductor models on your own sweeps, compare notebook results and export Verilog-A.
        </motion.p>
        <motion.div
          className="mt-9 flex flex-wrap gap-3"
          initial={{ opacity: 0, y: 14 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.9, ease, delay: 0.55 }}
        >
          <Link to="/fizi" className="btn-ink">
            Ask Fizi <ArrowUpRight size={16} />
          </Link>
          <Link to="/devices" className="btn-ghost">
            Device library
          </Link>
        </motion.div>
      </div>

      <motion.div
        style={{ y }}
        className="relative h-[420px] sm:h-[520px] lg:col-span-6 lg:-mr-12 lg:h-[min(760px,calc(100svh-110px))]"
        initial={{ opacity: 0, scale: 0.96 }}
        animate={{ opacity: 1, scale: 1 }}
        transition={{ duration: 1.4, ease, delay: 0.1 }}
      >
        <div className="absolute inset-[8%_4%_8%_10%] rounded-[44px] bg-sun-pale lg:inset-[10%_8%_10%_14%]" />
        <div className="absolute top-[18%] right-[10%] h-28 w-28 rounded-full bg-lime/70 lg:h-36 lg:w-36" />
        <div className="absolute inset-0">
          <HeroChip />
        </div>
        <div className="absolute bottom-[9%] left-[12%] hidden rounded-2xl border border-line bg-white/90 px-4 py-3 backdrop-blur sm:block">
          <p className="eyebrow">Neural model · on silicon</p>
          <p className="mt-1 text-sm font-semibold">Move your cursor to tilt the die</p>
        </div>
      </motion.div>
    </section>
  );
}

function Composer() {
  const { send } = useFizi();
  const navigate = useNavigate();
  const [q, setQ] = useState('');
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!q.trim()) return;
    void send(q.trim());
    navigate('/fizi');
  };
  return (
    <section className="wrap">
      <Reveal>
        <div className="relative overflow-hidden rounded-[36px] bg-lime px-6 py-12 sm:px-12 md:py-16">
          <div className="grid gap-10 lg:grid-cols-12 lg:items-end">
            <div className="lg:col-span-5">
              <p className="eyebrow text-ink/60">01 — Ask</p>
              <h2 className="display mt-4 text-[clamp(36px,4.6vw,64px)]">Start with a question.</h2>
            </div>
            <form onSubmit={submit} className="lg:col-span-7">
              <div className="flex items-end gap-3 rounded-3xl bg-white p-3 pl-5 shadow-[0_1px_0_rgba(0,0,0,0.04)]">
                <textarea
                  aria-label="Experiment question"
                  rows={2}
                  value={q}
                  onChange={(e) => setQ(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && !e.shiftKey) submit(e);
                  }}
                  placeholder="What device would you like to model?"
                  className="min-h-[64px] flex-1 resize-none bg-transparent py-2 text-lg outline-none placeholder:text-mute/70"
                />
                <button
                  className="grid h-12 w-12 shrink-0 place-items-center rounded-2xl bg-ink text-white transition-transform not-disabled:hover:-translate-y-0.5 disabled:opacity-30"
                  disabled={!q.trim()}
                  aria-label="Send to Fizi"
                >
                  <ArrowUp size={18} />
                </button>
              </div>
              <p className="mt-3 pl-2 text-sm text-ink/60">Ask Fizi about a device or a recorded run.</p>
            </form>
          </div>
        </div>
      </Reveal>
    </section>
  );
}

function Bento() {
  const { setDevice } = useStudio();
  const navigate = useNavigate();
  const open = (d: DeviceName) => {
    setDevice(d);
    navigate('/workspace');
  };
  const [finfet, rram] = devices;
  return (
    <section className="wrap mt-28">
      <div className="flex flex-wrap items-end justify-between gap-6">
        <Reveal>
          <p className="eyebrow">02 — Devices</p>
          <h2 className="display mt-4 max-w-2xl text-[clamp(36px,4.6vw,64px)]">
            Templates built on device physics.
          </h2>
        </Reveal>
        <Link to="/devices" className="group inline-flex items-center gap-2 text-sm font-semibold">
          View library <ArrowRight size={16} className="transition-transform group-hover:translate-x-1" />
        </Link>
      </div>

      <div className="mt-12 grid auto-rows-[minmax(0,auto)] gap-4 md:grid-cols-6">
        {/* FinFET — feature tile */}
        <ImageReveal className="rounded-[28px] md:col-span-4 md:row-span-2">
          <button
            onClick={() => open('FinFET')}
            className="group relative block h-[440px] w-full bg-white text-left md:h-full md:min-h-[600px]"
          >
            <div className="dot-grid absolute inset-0 opacity-60" />
            <div className="absolute inset-0">
              <FinFETView />
            </div>
            <div className="absolute inset-x-0 top-0 flex items-start justify-between p-7">
              <div>
                <p className="eyebrow">{finfet.kind}</p>
                <h3 className="mt-2 text-4xl font-semibold tracking-tight">{finfet.name}</h3>
              </div>
              <span className="grid h-11 w-11 place-items-center rounded-full bg-ink text-white transition-transform duration-500 group-hover:rotate-45">
                <ArrowUpRight size={18} />
              </span>
            </div>
            <p className="absolute bottom-7 left-7 text-sm font-medium text-mute">{finfet.source}</p>
          </button>
        </ImageReveal>

        {/* RRAM */}
        <ImageReveal className="rounded-[28px] md:col-span-2" delay={0.1}>
          <button
            onClick={() => navigate('/devices/reram')}
            className="group relative block h-[300px] w-full bg-sun-pale text-left"
          >
            <div className="absolute inset-0 top-10">
              <RRAMView />
            </div>
            <div className="absolute inset-x-0 top-0 flex items-start justify-between p-6">
              <div>
                <p className="eyebrow">{rram.kind}</p>
                <h3 className="mt-1.5 text-2xl font-semibold tracking-tight">{rram.name}</h3>
              </div>
              <ArrowUpRight size={18} className="transition-transform duration-500 group-hover:rotate-45" />
            </div>
          </button>
        </ImageReveal>

        {/* Wafer */}
        <ImageReveal className="rounded-[28px] md:col-span-2" delay={0.2}>
          <div className="relative h-[300px] bg-ink text-white">
            <div className="absolute inset-0 top-6">
              <WaferView />
            </div>
            <div className="absolute top-0 left-0 p-6">
              <p className="eyebrow text-white/50">Scale</p>
              <h3 className="mt-1.5 text-2xl font-semibold tracking-tight">Wafer to model</h3>
            </div>
          </div>
        </ImageReveal>

        {/* Constraints strip */}
        <Reveal className="md:col-span-3">
          <div className="flex h-full flex-col justify-between gap-10 rounded-[28px] border border-line bg-white p-7">
            <p className="eyebrow">Physics constraints</p>
            <ul className="space-y-3">
              {[...finfet.constraints.slice(0, 2), ...rram.constraints.slice(0, 1)].map((c) => (
                <li key={c} className="flex items-center gap-3 text-lg font-semibold tracking-tight">
                  <span className="h-2 w-2 rounded-full bg-lime ring-4 ring-lime/30" />
                  {c}
                </li>
              ))}
            </ul>
          </div>
        </Reveal>

        {/* Export */}
        <Reveal className="md:col-span-3" delay={0.1}>
          <Link
            to="/lab?view=simulator"
            className="group flex h-full flex-col justify-between gap-10 rounded-[28px] bg-lime-soft p-7"
          >
            <p className="eyebrow text-ink/60">Output</p>
            <div className="flex items-end justify-between gap-4">
              <p className="font-mono text-[clamp(28px,3vw,40px)] font-semibold tracking-tight">.va</p>
              <span className="text-sm font-semibold">
                Verilog-A for SPICE{' '}
                <ArrowUpRight
                  size={14}
                  className="inline transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5"
                />
              </span>
            </div>
          </Link>
        </Reveal>
      </div>
    </section>
  );
}

function Process() {
  return (
    <section className="wrap mt-32 grid gap-12 lg:grid-cols-12">
      <div className="lg:col-span-5">
        <Reveal>
          <p className="eyebrow">03 — Process</p>
          <h2 className="display mt-4 text-[clamp(36px,4.6vw,64px)]">One pipeline. Four steps.</h2>
        </Reveal>
        <Parallax offset={40} className="mt-10 hidden h-[360px] lg:block">
          <div className="relative h-full overflow-hidden rounded-[28px] bg-white">
            <div className="dot-grid absolute inset-0 opacity-50" />
            <NeuralView />
          </div>
        </Parallax>
      </div>
      <ol className="lg:col-span-6 lg:col-start-7">
        {pipeline.map((p, i) => (
          <Reveal key={p.step} delay={i * 0.06}>
            <li className="group flex items-baseline gap-6 border-t border-line py-8 last:border-b">
              <span className="font-mono text-sm text-mute">0{i + 1}</span>
              <div className="flex-1">
                <h3 className="text-3xl font-semibold tracking-tight transition-transform duration-500 group-hover:translate-x-2 md:text-4xl">
                  {p.step}
                </h3>
                <p className="mt-2 text-mute">{p.detail}</p>
              </div>
              <span className="h-3 w-3 shrink-0 rounded-full bg-line transition-colors duration-500 group-hover:bg-lime" />
            </li>
          </Reveal>
        ))}
      </ol>
    </section>
  );
}

function Play() {
  return (
    <section className="wrap mt-32">
      <Reveal>
        <Link to="/lab" className="group relative block overflow-hidden rounded-[36px] bg-ink text-white">
          <GateKeeperAmbient className="absolute inset-0" />
          <div className="pointer-events-none absolute inset-0 bg-gradient-to-r from-[#141414] via-[#141414]/70 to-transparent" />
          <div className="relative grid min-h-[460px] content-between gap-10 p-7 sm:p-12 md:min-h-[520px] md:max-w-[58%]">
            <p className="eyebrow text-white/50">04 — Physics Lab</p>
            <div>
              <h2 className="display text-[clamp(36px,4.6vw,64px)]">
                Herd electrons. <span className="text-lime">Beat the board.</span>
              </h2>
              <p className="mt-5 max-w-md text-white/65">
                A live Drude-transport simulation with Coulomb repulsion and charged traps. Your cursor is the gate
                — steer the current into the drain in 60 seconds.
              </p>
              <span className="btn-lime mt-8 transition-transform duration-500 group-hover:-translate-y-0.5">
                Play Gate Keeper{' '}
                <ArrowUpRight size={16} className="transition-transform duration-500 group-hover:rotate-45" />
              </span>
            </div>
          </div>
        </Link>
      </Reveal>
    </section>
  );
}

function Recent() {
  const latest = useLab().lab?.runs[0];
  return (
    <section className="wrap mt-32">
      <Reveal>
        <div className="grid gap-8 rounded-[36px] bg-sun px-6 py-12 sm:px-12 md:grid-cols-12 md:items-center md:py-14">
          <div className="md:col-span-7">
            <p className="eyebrow text-ink/60">05 — Recent experiments</p>
            <h2 className="display mt-4 text-[clamp(32px,4vw,56px)]">
              {latest ? templates[latest.device][0] + ' · ' + latest.status : 'Experiment history'}
            </h2>
            <p className="mt-4 max-w-md text-ink/70">
              {latest ? label(latest) : 'Explore the notebook templates to start a run.'}
            </p>
          </div>
          <div className="flex flex-wrap gap-3 md:col-span-5 md:justify-end">
            <Link to="/fizi" className="btn-ink">
              New experiment <ArrowUpRight size={16} />
            </Link>
            <Link to="/experiments" className="btn border border-ink/20 bg-sun-pale text-ink hover:bg-white">
              View all
            </Link>
          </div>
        </div>
      </Reveal>
    </section>
  );
}

export default function Home() {
  return (
    <>
      <Hero />
      <Composer />
      <Bento />
      <Process />
      <Play />
      <Recent />
    </>
  );
}
