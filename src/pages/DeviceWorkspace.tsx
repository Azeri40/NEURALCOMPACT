import { Link, useParams, useSearchParams } from 'react-router-dom';
import { useState } from 'react';
import {
  ArrowLeft,
  ArrowUpRight,
  BookOpen,
  Boxes,
  ChartSpline,
  CircuitBoard,
  FileCode2,
  Paperclip,
} from 'lucide-react';
import { Diagram, Exports, label, Results, templates, uploaded, useLab, type Run } from '../lab';
import { profiles } from '../devices/profiles';
import { Notebook } from '../devices/Notebook';
import { Compare, Dataset, Source } from '../devices/Explore';

const tabs = [
  ['overview', 'Overview', Boxes],
  ['applications', 'Applications', BookOpen],
  ['notebook', 'Notebook', FileCode2],
  ['benchmarks', 'Benchmarks', ChartSpline],
  ['verilog', 'Verilog-A', CircuitBoard],
] as const;
const card = 'min-w-0 rounded-3xl border border-line bg-white p-6 sm:p-8';
export default function DeviceWorkspace() {
  const { id = '' } = useParams();
  const { lab, error } = useLab();
  const [params, set] = useSearchParams();
  const info = lab?.devices[id];
  if (!info || !Object.hasOwn(templates, id))
    return (
      <main className="wrap py-20">
        {error ? 'Local lab unavailable.' : !lab ? 'Opening template…' : 'Unknown template.'}{' '}
        <Link className="underline" to="/devices">
          Device Library
        </Link>
      </main>
    );
  const [name, model, , corner] = templates[id],
    p = profiles[id];
  const tab = tabs.find(([key]) => key === params.get('tab'))?.[0] ?? 'overview';
  const runs = lab!.runs.filter((r) => r.device === id && r.status === 'complete');
  const base = runs.find((r) => !uploaded(r));
  const requested = runs.find((r) => r.id === params.get('run'));
  const run = requested ?? runs.find(uploaded) ?? base;
  const comparison = run && uploaded(run) ? run : runs.find(uploaded);
  const reference = run && !uploaded(run) ? run : base;
  const change = (key: string, rid?: string) => set({ tab: key, ...(rid ? { run: rid } : {}) });
  return (
    <main key={id} className="wrap min-w-0 pb-20 pt-7">
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <Link to="/devices" className="inline-flex items-center gap-2 text-sm font-semibold text-mute">
          <ArrowLeft size={16} /> Device Library
        </Link>
        <span className="eyebrow">
          {p.kind} / {model}
        </span>
      </div>
      <div className="mb-7 flex flex-wrap items-center justify-between gap-5">
        <div>
          <h1 className="display text-[clamp(40px,5vw,72px)]">{name}</h1>
          <p className="mt-3 text-base text-mute">
            {p.title} · {corner}
          </p>
        </div>
        <Link className="btn-ink" to={'/fizi?device=' + id}>
          <Paperclip size={16} /> Retrain with Fizi
        </Link>
      </div>
      <nav
        className="mb-7 flex flex-wrap gap-1 rounded-3xl border border-line bg-white p-1.5 sm:w-fit"
        aria-label="Device sections"
      >
        {tabs.map(([key, title, Icon]) => (
          <button
            key={key}
            aria-current={tab === key ? 'page' : undefined}
            className={
              'flex items-center gap-2 rounded-full px-3 py-2.5 text-xs font-bold sm:px-5 sm:text-sm ' +
              (tab === key ? 'bg-lime' : 'hover:bg-canvas')
            }
            onClick={() => change(key, requested?.id)}
          >
            <Icon size={16} />
            {title}
          </button>
        ))}
      </nav>
      {tab === 'overview' && (
        <>
          <div className="grid items-stretch gap-5 lg:grid-cols-2">
            <section className="flex min-w-0 flex-col justify-between gap-6 rounded-3xl bg-ink p-7 text-white sm:p-9">
              <div>
                <p className="eyebrow text-lime">Operating principle</p>
                <h2 className="mb-4 mt-5 text-3xl font-semibold tracking-tight">{p.title}</h2>
                <p className="leading-relaxed text-white/80">{p.principle}</p>
              </div>
              <div className="border-t border-white/20 pt-5">
                <p className="eyebrow text-white/60">Project data</p>
                <p className="mt-2 font-semibold">{p.source}</p>
                <p className="mt-2 text-sm leading-relaxed text-white/75">{p.domain}</p>
              </div>
              <div className="flex flex-wrap gap-3">
                <button className="btn-lime" onClick={() => change('notebook')}>
                  Read notebook <ArrowUpRight size={16} />
                </button>
                <button className="btn border border-white/30" onClick={() => change('benchmarks')}>
                  Compare runs
                </button>
              </div>
            </section>
            <Structure id={id} />
          </div>
          <div className="my-5 grid gap-5 md:grid-cols-2">
            <section className={card}>
              <h2 className="text-xl font-bold">Physics constraints</h2>
              <p className="mt-3 leading-relaxed">{p.physics}</p>
              <p className="mb-2 mt-5 font-semibold">Model limits</p>
              <p className="text-sm leading-relaxed text-mute">{p.limit}</p>
            </section>
            <a
              className={card}
              href={'/api/lab/templates/' + id + '/architecture'}
              target="_blank"
              rel="noreferrer"
            >
              <h2 className="text-xl font-bold">{model} architecture ↗</h2>
              <img
                className="mt-4 h-48 w-full object-contain"
                src={'/api/lab/templates/' + id + '/architecture'}
                alt={model + ' network architecture'}
              />
            </a>
          </div>
          <Dataset id={id} files={Object.keys(info.data)} />
        </>
      )}
      {tab === 'applications' && (
        <div className="grid items-start gap-5 lg:grid-cols-[1.25fr_1fr]">
          <div className={card}>
            <p className="eyebrow">Commercial example</p>
            <h2 className="mb-5 mt-3 text-3xl font-semibold tracking-tight">{p.example}</h2>
            <p className="text-lg leading-relaxed">{p.story}</p>
            <h3 className="mb-3 mt-7 text-xl font-semibold">Circuit design</h3>
            <p className="leading-relaxed">{p.use}</p>
            <p className="mt-6 border-t border-line pt-4 text-sm text-mute">
              The commercial example illustrates the technology. All benchmarks on this page come from the project
              datasets.
            </p>
          </div>
          <div className="space-y-5">
            <div className="rounded-3xl bg-lime-soft p-7">
              <p className="eyebrow text-ink">Explore the data</p>
              <p className="my-4 text-lg font-semibold">{p.question}</p>
              <button onClick={() => change('benchmarks')} className="btn-ink">
                Open benchmarks ↗
              </button>
            </div>
            <div className={card}>
              <h2 className="mb-4 text-xl font-bold">Sources & further reading</h2>
              {p.refs.map(([title, url]) => (
                <a
                  key={url}
                  href={url}
                  target="_blank"
                  rel="noreferrer"
                  className="flex items-center justify-between gap-2 border-t border-line py-4 text-sm font-semibold hover:underline"
                >
                  {title}
                  <ArrowUpRight size={16} />
                </a>
              ))}
              {Object.keys(info.data).map((n) => (
                <a
                  key={n}
                  download
                  className="block break-all border-t border-line py-3 text-sm underline"
                  href={'/api/lab/templates/' + id + '/' + encodeURIComponent(n)}
                >
                  Project dataset · {n}
                </a>
              ))}
            </div>
          </div>
        </div>
      )}
      {tab === 'notebook' && (
        <Notebook id={id} book={info.book} runs={runs} run={requested} choose={(rid) => change('notebook', rid)} />
      )}
      {(tab === 'benchmarks' || tab === 'verilog') &&
        (run ? (
          <div className="min-w-0 space-y-5">
            <div className="flex flex-wrap items-center gap-4">
              <label className="flex min-w-0 flex-wrap items-center gap-3 text-sm font-bold">
                Experiment
                <select
                  aria-label="Experiment"
                  className="field w-auto max-w-full"
                  value={run.id}
                  onChange={(e) => change(tab, e.target.value)}
                >
                  {runs.map((r) => (
                    <option value={r.id} key={r.id}>
                      {label(r)}
                    </option>
                  ))}
                </select>
              </label>
              <button className="text-sm font-semibold underline" onClick={() => change('notebook', run.id)}>
                Executed notebook
              </button>
              <button
                className="text-sm font-semibold underline"
                onClick={() => change(tab === 'benchmarks' ? 'verilog' : 'benchmarks', run.id)}
              >
                {tab === 'benchmarks' ? 'View Verilog-A' : 'View benchmarks'} ↗
              </button>
            </div>
            {tab === 'benchmarks' ? (
              <>
                {comparison && reference ? (
                  <Compare key={comparison.id + reference.id} run={comparison} base={reference} />
                ) : (
                  <p className="text-sm text-mute">A project run and a retrained run are needed for comparison.</p>
                )}
                <Results key={run.id} run={run} base={base} showExport={false} />
              </>
            ) : (
              <ExportTab key={run.id} run={run} />
            )}
          </div>
        ) : (
          <p>No completed experiment. Retrain with Fizi to create one.</p>
        ))}
    </main>
  );
}
function ExportTab({ run }: { run: Run }) {
  const [name, set] = useState('');
  return (
    <>
      <Exports run={run} onVariant={set} />
      {name && <Source name={name} run={run} />}
    </>
  );
}
function Structure({ id }: { id: string }) {
  const { parts } = profiles[id];
  const [current, set] = useState(0);
  return (
    <section className="min-w-0 overflow-hidden rounded-3xl border border-line bg-white">
      <div className="relative">
        <Diagram id={id} />
        {parts.map(([x, y, name], i) => (
          <button
            key={name}
            style={{ left: x / 4.2 + '%', top: y / 2.48 + '%' }}
            aria-label={'Inspect ' + name}
            title={name}
            aria-pressed={i === current}
            onClick={() => set(i)}
            className={
              'absolute grid size-7 -translate-x-1/2 -translate-y-1/2 place-items-center rounded-full border-2 border-white text-xs font-bold shadow-md sm:size-8 ' +
              (i === current ? 'bg-ink text-lime ring-4 ring-white/50' : 'bg-white text-ink hover:scale-110')
            }
          >
            {i + 1}
          </button>
        ))}
      </div>
      <div className="p-5">
        <div className="flex flex-wrap gap-1">
          {parts.map(([, , title], i) => (
            <button
              key={title}
              className={
                'rounded-full px-3 py-2 text-xs font-semibold ' + (i === current ? 'bg-lime' : 'bg-canvas')
              }
              onClick={() => set(i)}
            >
              {i + 1} · {title}
            </button>
          ))}
        </div>
        <p className="mt-3 min-h-11 text-sm leading-relaxed" aria-live="polite">
          {parts[current][3]}
        </p>
        <p className="mt-2 text-xs text-mute">Conceptual cross-section · Select a marker to explore each part.</p>
      </div>
    </section>
  );
}
