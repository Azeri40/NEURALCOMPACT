import { ArrowUpRight, Check, Loader2 } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { scoresApi, type Submission } from '../api/endpoints';
import { materialsApi, type MaterialDevice } from '../api/materials';
import { useAuth } from '../auth';
import { Leaderboard } from '../components/Leaderboard';
import { PageIntro, Reveal } from '../components/Motion';
import { GateKeeper } from '../game/GateKeeper';
import { GAME_ID, type RoundResult } from '../game/rules';

const BEST_KEY = `compactai.best.${GAME_ID}`;
/** A guest's last round, saved so it can be submitted right after they sign up. */
const PENDING_KEY = `compactai.pending.${GAME_ID}`;

type Save =
  | { kind: 'idle' }
  | { kind: 'saving' }
  | { kind: 'saved'; result: Submission }
  | { kind: 'guest' }
  | { kind: 'error'; message: string };

const physics = [
  {
    name: 'Drude transport',
    formula: 'm·dv/dt = qE − m·v/τ',
    text: 'Electrons accelerate in the field and lose momentum to lattice scattering, so they reach a drift velocity instead of speeding up forever.',
  },
  {
    name: 'Coulomb repulsion',
    formula: 'F ∝ q² / r²',
    text: 'Every electron pushes on every other one. Pack too many under the gate and the cloud spreads out on its own.',
  },
  {
    name: 'Gate field',
    formula: 'E ∝ V_G · r / (r² + a²)',
    text: 'Your cursor is the gate electrode. Positive gate voltage pulls the channel charge toward it, negative voltage pushes it away.',
  },
  {
    name: 'Thermal noise',
    formula: '⟨δv²⟩ ∝ k_B·T',
    text: 'Random kicks make the motion diffusive — no two rounds are the same, and a careless electron wanders into a trap.',
  },
];

function readBest() {
  return Number(localStorage.getItem(BEST_KEY) ?? 0) || 0;
}

export default function Lab() {
  const { user } = useAuth();
  const [best, setBest] = useState(readBest);
  const [save, setSave] = useState<Save>({ kind: 'idle' });
  const [boardKey, setBoardKey] = useState(0);

  const submit = useCallback((result: RoundResult) => {
    setSave({ kind: 'saving' });
    scoresApi
      .submit(GAME_ID, result.points, result.efficiency)
      .then((res) => {
        sessionStorage.removeItem(PENDING_KEY);
        setSave({ kind: 'saved', result: res });
        setBoardKey((k) => k + 1);
      })
      .catch((e: Error) => setSave({ kind: 'error', message: e.message }));
  }, []);

  const finish = (result: RoundResult) => {
    if (result.points > best) {
      localStorage.setItem(BEST_KEY, String(result.points));
      setBest(result.points);
    }
    if (user) {
      submit(result);
    } else {
      sessionStorage.setItem(PENDING_KEY, JSON.stringify(result));
      setSave({ kind: 'guest' });
    }
  };

  // Coming back from sign-up with a guest round waiting: save it now.
  useEffect(() => {
    const pending = sessionStorage.getItem(PENDING_KEY);
    if (!user || !pending) return;
    sessionStorage.removeItem(PENDING_KEY); // claim it first so a re-run cannot submit twice
    submit(JSON.parse(pending) as RoundResult);
  }, [user, submit]);

  return (
    <>
      <PageIntro
        index="Physics Lab"
        title={
          <>
            Play with <span className="relative inline-block">the physics.<span className="absolute inset-x-0 bottom-[0.08em] -z-10 h-[0.28em] rounded-sm bg-lime" /></span>
          </>
        }
        lead="A real-time electron transport simulation you steer by hand. The same physics our compact models have to respect — now with a high score."
      />

      <section className="wrap">
        <Reveal>
          <GateKeeper
            className="relative h-[min(660px,78svh)] min-h-[460px] rounded-[32px]"
            onFinish={finish}
            best={best || undefined}
            resultFooter={<SaveStatus save={save} />}
          />
        </Reveal>
      </section>

      <section className="wrap mt-16 grid gap-4 lg:grid-cols-12">
        <div className="grid gap-4 sm:grid-cols-2 lg:col-span-7">
          {physics.map((p, i) => (
            <Reveal key={p.name} delay={i * 0.06}>
              <article className="group h-full rounded-[28px] border border-line bg-white p-6 transition-colors hover:border-ink/20">
                <p className="eyebrow">0{i + 1}</p>
                <h3 className="mt-3 text-xl font-semibold tracking-tight">{p.name}</h3>
                <p className="mt-3 inline-block rounded-lg bg-canvas px-2.5 py-1 font-mono text-sm transition-colors group-hover:bg-lime-soft">{p.formula}</p>
                <p className="mt-3 text-sm leading-relaxed text-mute">{p.text}</p>
              </article>
            </Reveal>
          ))}
        </div>
        <Reveal className="lg:col-span-5" delay={0.1}>
          <Leaderboard game={GAME_ID} refreshKey={boardKey} />
        </Reveal>
      </section>
      <LabDevices />
    </>
  );
}

/** The lab's devices with measured or simulated data in the materials folder. */
function LabDevices() {
  const [devices, setDevices] = useState<MaterialDevice[]>([]);
  useEffect(() => {
    materialsApi
      .devices()
      .then((r) => setDevices(r.devices.filter((d) => d.files.length > 0)))
      .catch(() => setDevices([]));
  }, []);
  if (!devices.length) return null;
  return (
    <section className="wrap mt-16">
      <Reveal>
        <p className="eyebrow">Device data</p>
      </Reveal>
      <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {devices.map((d, i) => (
          <Reveal key={d.id} delay={i * 0.04}>
            <Link to={`/devices/${d.id}`} className="group block h-full rounded-[28px] border border-line bg-white p-6 transition-colors hover:border-ink/20">
              <p className="eyebrow">{d.kind}</p>
              <h3 className="mt-3 flex items-center justify-between text-xl font-semibold tracking-tight">
                {d.name} <ArrowUpRight size={18} className="text-mute transition-colors group-hover:text-ink" />
              </h3>
              <p className="mt-3 inline-block rounded-lg bg-canvas px-2.5 py-1 font-mono text-xs transition-colors group-hover:bg-lime-soft">
                {d.datasets.length} dataset{d.datasets.length === 1 ? '' : 's'}
                {d.verilog_a.length ? ` · ${d.verilog_a.length} Verilog-A reported` : ''}
              </p>
              <p className="mt-3 text-sm leading-relaxed text-mute">{d.datasets[0]?.title ?? d.files[0]?.title}</p>
            </Link>
          </Reveal>
        ))}
      </div>
    </section>
  );
}

function SaveStatus({ save }: { save: Save }) {
  switch (save.kind) {
    case 'saving':
      return (
        <p className="flex items-center gap-2 text-sm text-mute">
          <Loader2 size={14} className="animate-spin" /> Saving to the leaderboard…
        </p>
      );
    case 'saved':
      return (
        <p className="flex items-center gap-2 rounded-2xl bg-lime-soft px-4 py-3 text-sm font-semibold">
          <Check size={16} />
          {save.result.personalBest ? 'New personal best! ' : 'Saved. '}
          You are #{save.result.rank} on the leaderboard.
        </p>
      );
    case 'guest':
      return (
        <Link to="/join?next=/lab" className="group flex items-center justify-between gap-3 rounded-2xl bg-sun-pale px-4 py-3 text-sm font-semibold">
          Create an account to save this score
          <ArrowUpRight size={16} className="transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5" />
        </Link>
      );
    case 'error':
      return <p className="rounded-2xl bg-canvas px-4 py-3 text-sm text-mute">Score not saved — {save.message}</p>;
    default:
      return null;
  }
}
