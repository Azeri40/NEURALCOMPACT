import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { Activity, Loader2, Play, Download, Gamepad2 } from 'lucide-react';
import PhysicsLab from './PhysicsLab';
import { api } from '../api/client';
import { file, label, templates, useLab, type Run } from '../lab';
import { ResultChart, type Series } from '../components/ResultChart';

type Simulation = {
  state: 'idle' | 'running' | 'queued' | 'failed' | 'complete';
  available: boolean;
  message?: string;
  updated?: string;
  report?: {
    passed: boolean;
    compiled?: boolean;
    converged?: boolean;
    bench: string;
    limit: number;
    errors?: Record<string, number>;
    error?: string;
  };
  charts?: { title: string; xLabel: string; yLabel: string; series: Series[] }[];
};
const selector = 'mt-2 block w-full rounded-xl border border-line bg-canvas p-3 text-sm font-medium text-ink';
const models = (r: Run) => r.files?.filter((n) => n.endsWith('.va')) ?? [];

export default function Lab() {
  const [params] = useSearchParams();
  const simulator = params.get('view') !== 'game' && (params.has('run') || params.get('view') === 'simulator');
  function switchTo(view: string) {
    const next = new URLSearchParams(params);
    next.set('view', view);
    return '/lab?' + next;
  }
  const pill =
    'flex items-center justify-center gap-2 rounded-full px-3 py-3 text-xs font-bold sm:px-6 sm:text-sm ';
  return (
    <main className="pb-12">
      <div className="wrap flex flex-wrap items-center justify-between gap-4 py-7">
        <h1 className="display text-4xl sm:text-5xl">
          {simulator ? 'Verilog-A simulator' : 'Electron transport'}
        </h1>
        <nav aria-label="Lab activities" className="inline-flex rounded-full border border-line bg-white p-1">
          <Link
            to={switchTo('game')}
            aria-current={!simulator ? 'page' : undefined}
            className={pill + (!simulator ? 'bg-lime' : 'hover:bg-canvas')}
          >
            <Gamepad2 size={17} /> Gate Keeper
          </Link>
          <Link
            to={switchTo('simulator')}
            aria-current={simulator ? 'page' : undefined}
            className={pill + (simulator ? 'bg-lime' : 'hover:bg-canvas')}
          >
            <Activity size={17} /> Verilog-A
          </Link>
        </nav>
      </div>
      {simulator ? <Simulator /> : <PhysicsLab />}
    </main>
  );
}

function Simulator() {
  const { lab, error } = useLab();
  const [params, set] = useSearchParams();
  const runs = lab?.runs.filter((r) => r.status === 'complete' && models(r).length) ?? [];
  const devices = [...new Set(runs.map((r) => r.device))].sort();
  const run = params.has('run') ? runs.find((r) => r.id === params.get('run')) : runs[0];
  const names = run ? models(run) : [];
  const name = params.has('model')
    ? names.find((n) => n === params.get('model'))
    : (names.find((n) => /base|W5nm|f100Hz|A1_L20|_APA200/.test(n)) ?? names[0]);
  return (
    <div className="wrap">
      {error ? (
        'Cannot reach your local lab.'
      ) : !lab ? (
        'Loading experiments…'
      ) : runs.length && (!run || !name) ? (
        <Link className="underline" to="/lab?view=simulator">
          Selection unavailable. Choose another model ↗
        </Link>
      ) : !run || !name ? (
        <Link className="underline" to="/devices">
          Train a device to start simulating ↗
        </Link>
      ) : (
        <div className="grid items-start gap-6 lg:grid-cols-[minmax(290px,340px)_minmax(0,1fr)]">
          <aside className="min-w-0 rounded-3xl border border-line bg-white p-6">
            <h2 className="mb-6 flex items-center gap-2 text-xl font-bold">
              <Activity size={20} /> Test setup
            </h2>
            <div className="space-y-5 text-sm font-semibold">
              <label className="block">
                Device
                <select
                  className={selector}
                  value={run.device}
                  onChange={(e) => set({ run: runs.find((r) => r.device === e.target.value)!.id })}
                >
                  {devices.map((k) => (
                    <option key={k} value={k}>
                      {templates[k][0]}
                    </option>
                  ))}
                </select>
              </label>
              <label className="block">
                Experiment
                <select className={selector} value={run.id} onChange={(e) => set({ run: e.target.value })}>
                  {runs
                    .filter((r) => r.device === run.device)
                    .map((r) => (
                      <option key={r.id} value={r.id}>
                        {label(r)}
                      </option>
                    ))}
                </select>
              </label>
              <label className="block">
                Verilog-A variant
                <select
                  className={selector}
                  value={name}
                  onChange={(e) => set({ run: run.id, model: e.target.value })}
                >
                  {names.map((n) => (
                    <option key={n}>{n}</option>
                  ))}
                </select>
              </label>
            </div>
            <p className="mt-5 break-all font-mono text-xs text-mute">{name}</p>
            <p className="my-5 border-t border-line pt-5 text-sm leading-relaxed">{templates[run.device][5]}</p>
            <Link className="text-sm font-semibold underline" to={'/experiments?run=' + run.id}>
              View experiment ↗
            </Link>
          </aside>
          <SimulationPanel key={run.id + name} run={run} name={name} />
        </div>
      )}
    </div>
  );
}

function SimulationPanel({ run, name }: { run: Run; name: string }) {
  const url = '/api/lab/simulate/' + run.id + '/' + encodeURIComponent(name);
  const [result, update] = useState<Simulation>();
  const [error, fail] = useState('');
  const [cycle, refresh] = useState(0);
  const [sending, send] = useState(false);
  const [requestError, setRequestError] = useState('');
  const [tab, select] = useState(0);
  const busy = sending || result?.state === 'running' || result?.state === 'queued';
  useEffect(() => {
    let live = true;
    let timer: number | undefined;
    async function poll() {
      try {
        const s = await api<Simulation>(url);
        if (!live) return;
        update(s);
        fail('');
        if (s.state === 'running' || s.state === 'queued' || (!s.report && s.state === 'idle'))
          timer = window.setTimeout(poll, 1500);
      } catch (e) {
        if (live) fail((e as Error).message);
      }
    }
    if (!sending) void poll();
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [url, cycle, sending]);
  async function start() {
    fail('');
    setRequestError('');
    send(true);
    try {
      await api(url, { method: 'POST', json: {} });
      update({ state: 'queued', available: true });
    } catch (e) {
      setRequestError((e as Error).message);
    } finally {
      send(false);
    }
  }
  const info = result?.report,
    chart = result?.charts?.[tab] ?? result?.charts?.[0];
  const sampled = ['reram', 'feram', 'gan_rf'].includes(run.device);
  return (
    <section className="min-w-0 space-y-5">
      <div className="rounded-3xl bg-ink p-6 text-white md:p-8">
        <div className="flex flex-wrap items-center justify-between gap-5">
          <div>
            <p className="eyebrow text-lime">OpenVAF + ngspice</p>
            <h2 className="mt-3 text-2xl font-semibold tracking-tight" aria-live="polite">
              {busy
                ? result?.state === 'queued'
                  ? 'Simulation queued'
                  : 'Simulating…'
                : result?.state === 'failed'
                  ? 'Rerun failed'
                  : info
                    ? info.passed
                      ? 'Verification passed'
                      : 'Verification failed'
                    : result
                      ? 'Ready to simulate'
                      : 'Checking simulator…'}
            </h2>
          </div>
          <button disabled={busy || !result?.available} onClick={start} className="btn-lime disabled:opacity-60">
            {busy ? <Loader2 className="animate-spin" size={17} /> : <Play size={16} />} Run simulation
          </button>
        </div>
        <p className="mt-5 text-sm leading-relaxed text-white/75">
          Compile the selected model, run its test decks and compare with the trained Python model on this
          computer.
        </p>
        {sampled && (
          <p className="mt-2 text-sm text-sun">
            Sampled operating points · The control deck advances the network once per sample. Standalone transient
            analysis is unsupported.
          </p>
        )}
        {result && !result.available && (
          <p className="mt-3 text-sun">OpenVAF or ngspice is missing from the server PATH.</p>
        )}
        {(requestError || error || result?.message || info?.error) && (
          <p role="alert" className="mt-4 break-words text-sm text-sun">
            {requestError || error || result?.message || info?.error}{' '}
            <button
              className="underline"
              onClick={() => {
                setRequestError('');
                refresh((c) => c + 1);
              }}
            >
              Refresh
            </button>
          </p>
        )}
        {info && !busy && (
          <>
            <p className="mt-5 text-sm">
              {result?.state === 'failed' ? 'Previous result' : 'Last check'} ·{' '}
              {new Date(result.updated!).toLocaleString()}
            </p>
            <div className="mt-4 grid gap-4 border-t border-white/20 pt-4 sm:grid-cols-3">
              {['Compilation', 'Convergence', 'Peak error'].map((text, i) => (
                <div key={text}>
                  <p className="text-xs text-white/65">{text}</p>
                  <p className="mt-1 font-mono text-lg">
                    {
                      [
                        info.compiled ? 'Passed' : 'Failed',
                        info.converged ? 'Passed' : 'Unconfirmed',
                        info.errors ? Math.max(...Object.values(info.errors)).toExponential(3) : '—',
                      ][i]
                    }
                  </p>
                </div>
              ))}
            </div>
          </>
        )}
      </div>
      {!busy && chart && (
        <div className="rounded-3xl border border-line bg-white p-5 sm:p-7">
          <div className="mb-6 flex flex-wrap gap-2">
            {result?.charts?.map((c, i) => (
              <button
                key={c.title}
                aria-pressed={chart === c}
                className={
                  'rounded-full px-4 py-2 text-xs font-semibold ' +
                  (chart === c ? 'bg-lime' : 'bg-canvas hover:bg-lime-soft')
                }
                onClick={() => select(i)}
              >
                {c.title}
              </button>
            ))}
          </div>
          <div className="h-96">
            <ResultChart {...chart} />
          </div>
        </div>
      )}
      {info && !busy && (
        <div className="rounded-3xl border border-line bg-white p-6">
          <p className="eyebrow">Numerical parity</p>
          <h3 className="my-3 text-xl font-semibold">{info.bench}</h3>
          <p className="text-sm text-mute">
            Maximum absolute difference divided by peak absolute Python output per signal. Limit{' '}
            {info.limit.toExponential(0)}.
          </p>
          {Object.entries(info.errors ?? {}).map(([signal, value]) => (
            <div className="mt-3 flex justify-between border-t border-line pt-3 font-mono text-sm" key={signal}>
              <span>{signal}</span>
              <span>{value.toExponential(4)}</span>
            </div>
          ))}
          {info.passed && (
            <div className="mt-5 flex flex-wrap items-center gap-4 text-sm font-semibold">
              <a className="btn-ink" href={file(run, name.replace(/\.va$/, '.zip'))} download>
                <Download size={16} /> Source + decks
              </a>
              <a className="underline" href={file(run, name.replace(/\.va$/, '.json'))} download>
                Parity report
              </a>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
