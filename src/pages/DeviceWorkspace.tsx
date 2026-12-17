import 'katex/dist/katex.min.css';
import { ArrowLeft, Check, ChevronRight, Download, FileText, Loader2, Minus, X } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import { Link, useParams } from 'react-router-dom';
import rehypeKatex from 'rehype-katex';
import remarkGfm from 'remark-gfm';
import remarkMath from 'remark-math';
import {
  download,
  exportPath,
  fetchBlob,
  figurePath,
  saveBlob,
  workspaceApi,
  type AnalysisResult,
  type DatasetProfile,
  type DeviceWorkspace as Workspace,
  type FigureInfo,
  type NotebookInfo,
} from '../api/materials';
import { MaterialsData } from '../components/MaterialsData';
import { PageIntro, Reveal } from '../components/Motion';
import { ResultChart } from '../components/ResultChart';

type Tab = 'overview' | 'data' | 'analysis' | 'model' | 'training' | 'results' | 'figures';

const pill = (on: boolean) => 'rounded-full px-3.5 py-1.5 text-xs font-semibold transition-colors ' + (on ? 'bg-ink text-white' : 'text-mute hover:text-ink');
const card = 'rounded-[28px] border border-line bg-white p-6 sm:p-8';
const fmt = (v: unknown) => (v === null || v === undefined ? '—' : typeof v === 'number' ? (Math.abs(v) !== 0 && (Math.abs(v) < 1e-3 || Math.abs(v) >= 1e5) ? v.toExponential(3) : String(v)) : String(v));

/** One device's materials: measured data, deterministic analyses, the notebook model, its recorded training and figures. */
export default function DeviceWorkspace() {
  const { id = '' } = useParams();
  const [ws, setWs] = useState<Workspace | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>('overview');

  useEffect(() => {
    setWs(null);
    setError(null);
    setTab('overview');
    workspaceApi
      .device(id)
      .then(setWs)
      .catch((e) => setError(e instanceof Error ? e.message : 'Unavailable'));
  }, [id]);

  const tabs = useMemo(() => {
    if (!ws) return [] as [Tab, string][];
    const t: [Tab, string][] = [['overview', 'Overview']];
    if (ws.datasets.some((d) => d.plots?.length || d.columns?.length)) t.push(['data', 'Data']);
    if (ws.datasets.some((d) => d.analysis)) t.push(['analysis', 'Analysis']);
    if (ws.notebooks.length) t.push(['model', 'Model']);
    if (ws.notebooks.some((n) => n.training.length)) t.push(['training', 'Training']);
    if (ws.notebooks.some((n) => n.outputs.length)) t.push(['results', 'Recorded results']);
    if (ws.figures.length) t.push(['figures', 'Figures']);
    return t;
  }, [ws]);

  if (error) {
    return (
      <section className="wrap py-24">
        <p className="eyebrow">Device Library</p>
        <p className="mt-4 text-lg text-mute">{error}</p>
        <Link to="/devices" className="btn-ghost mt-8 inline-flex">
          <ArrowLeft size={16} /> Device Library
        </Link>
      </section>
    );
  }
  if (!ws) {
    return (
      <section className="wrap grid min-h-[50vh] place-items-center">
        <Loader2 className="animate-spin text-mute" />
      </section>
    );
  }

  const nb = ws.notebooks[0];
  return (
    <>
      <PageIntro index={`Device Library · ${ws.kind}`} title={ws.name} lead={nb?.title ?? (ws.files.length ? 'Measured data' : 'No materials for this device yet')}>
        <Link to="/devices" className="btn-ghost">
          <ArrowLeft size={16} /> Device Library
        </Link>
      </PageIntro>

      <section className="wrap">
        {tabs.length > 1 && (
          <div className="mb-8 flex w-fit max-w-full flex-wrap gap-1 rounded-full bg-white p-1 ring-1 ring-line" role="tablist">
            {tabs.map(([k, label]) => (
              <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)} className={pill(tab === k)}>
                {label}
              </button>
            ))}
          </div>
        )}
        {tab === 'overview' && <Overview ws={ws} />}
        {tab === 'data' && <DataTab ws={ws} />}
        {tab === 'analysis' && <AnalysisTab ws={ws} />}
        {tab === 'model' && <ModelTab notebooks={ws.notebooks} />}
        {tab === 'training' && <TrainingTab notebooks={ws.notebooks} />}
        {tab === 'results' && <ResultsTab notebooks={ws.notebooks} />}
        {tab === 'figures' && <FiguresTab figures={ws.figures} />}
      </section>
    </>
  );
}

// ------------------------------------------------------------------------------------------------

function Overview({ ws }: { ws: Workspace }) {
  const csv = ws.datasets.filter((d) => d.columns?.length);
  const params = csv.flatMap((d) => (d.columns ?? []).filter((c) => c.distinct !== undefined && c.distinct <= 24 && c.type !== 'text').map((c) => ({ d, c })));
  const structure = params.filter(({ d, c }) => (d.group_by ?? []).includes(c.name) || /(_nm|_um|_m|thickness|area|eps|tox|lg|L_um|W_um|D_nm|T_K|temp|freq)/i.test(c.name));
  const training = ws.notebooks.some((n) => n.training.length);
  const caps: [string, boolean, string][] = [
    ['Measured / simulated data', ws.datasets.length > 0, ws.datasets.length ? `${ws.datasets.length} dataset(s)` : 'No data files in materials'],
    ['Interactive analysis', ws.datasets.some((d) => d.analysis), ws.datasets.some((d) => d.analysis) ? 'Computed from the data files' : 'No dataset to analyse'],
    ['Model description', ws.notebooks.length > 0, ws.notebooks.length ? ws.notebooks.map((n) => n.path).join(', ') : 'No notebook in materials'],
    ['Recorded training & results', training, training ? 'From notebook outputs' : 'No recorded training log'],
    ['Reference vs predicted figures', ws.figures.length > 0, ws.figures.length ? `${ws.figures.length} figure(s) from notebook outputs` : 'No figures'],
    ['Verilog-A module files', false, ws.verilog_a.length ? `${ws.verilog_a.length} reported by the notebook; .va files are not in materials` : 'Not in materials'],
    ['Trained weights / live prediction', false, 'No trained weights in materials'],
    ['C–V characteristics', false, 'No C–V data in materials'],
    ['SPICE simulation', false, 'Not available in materials'],
  ];
  return (
    <div className="grid gap-4 lg:grid-cols-12">
      <Reveal className="lg:col-span-7">
        <div className={card}>
          <p className="eyebrow mb-4">Materials</p>
          {ws.files.length === 0 ? (
            <p className="text-mute">The materials folder has no files for {ws.name} yet.</p>
          ) : (
            <ul className="divide-y divide-line text-sm">
              {ws.files.map((f) => (
                <li key={f.path} className="grid grid-cols-12 gap-3 py-3">
                  <span className="col-span-7 flex items-center gap-2 font-mono text-xs break-all">
                    <FileText size={13} className="shrink-0 text-mute" /> {f.path}
                  </span>
                  <span className="col-span-2 text-xs text-mute">{f.kind}</span>
                  <span className="col-span-3 text-right text-xs text-mute">{f.detail}</span>
                </li>
              ))}
            </ul>
          )}
          {structure.length > 0 && (
            <>
              <p className="eyebrow mt-8 mb-4">Structure & parameters</p>
              <dl className="divide-y divide-line border-y border-line text-sm">
                {structure.map(({ d, c }) => (
                  <div key={d.id + c.name} className="grid grid-cols-3 gap-4 py-3">
                    <dt className="font-mono text-xs">
                      {c.name}
                      {c.unit ? <span className="text-mute"> ({c.unit})</span> : null}
                    </dt>
                    <dd className="col-span-2 font-mono text-xs break-words">{(c.values ?? []).map(String).join(', ')}</dd>
                  </div>
                ))}
              </dl>
            </>
          )}
        </div>
      </Reveal>
      <Reveal className="lg:col-span-5" delay={0.06}>
        <div className={card}>
          <p className="eyebrow mb-4">Capabilities</p>
          <ul className="space-y-3 text-sm">
            {caps.map(([label, ok, note]) => (
              <li key={label} className="flex gap-3">
                <span className={'mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-full ' + (ok ? 'bg-lime text-ink' : 'bg-canvas text-mute')}>
                  {ok ? <Check size={12} /> : <Minus size={12} />}
                </span>
                <span>
                  <span className="font-semibold">{label}</span>
                  <span className="block text-xs text-mute">{note}</span>
                </span>
              </li>
            ))}
          </ul>
          {ws.verilog_a.length > 0 && (
            <>
              <p className="eyebrow mt-8 mb-3">Verilog-A (reported)</p>
              <ul className="space-y-1 font-mono text-xs">
                {ws.verilog_a.map((v) => (
                  <li key={v.module} title={v.source}>
                    {v.module}
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>
      </Reveal>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------

function DataTab({ ws }: { ws: Workspace }) {
  const plottable = ws.datasets.filter((d) => d.plots?.length);
  const arrays = ws.datasets.filter((d) => d.arrays);
  return (
    <div className="space-y-4">
      {plottable.length > 0 && (
        <Reveal>
          <div className={card}>
            <MaterialsData datasets={plottable} />
          </div>
        </Reveal>
      )}
      {ws.datasets
        .filter((d) => d.columns?.length)
        .map((d) => (
          <Reveal key={d.id}>
            <div className={card}>
              <div className="mb-4 flex flex-wrap items-baseline justify-between gap-3">
                <p className="eyebrow">{d.title}</p>
                <ExportButton dataset={d} />
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-line text-left text-xs text-mute">
                      <th className="py-2 pr-4 font-medium">Column</th>
                      <th className="py-2 pr-4 font-medium">Unit</th>
                      <th className="py-2 pr-4 font-medium">Min</th>
                      <th className="py-2 pr-4 font-medium">Max</th>
                      <th className="py-2 font-medium">Distinct</th>
                    </tr>
                  </thead>
                  <tbody className="font-mono text-xs">
                    {d.columns!.map((c) => (
                      <tr key={c.name} className="border-b border-line/60">
                        <td className="py-2 pr-4">{c.name}</td>
                        <td className="py-2 pr-4 text-mute">{c.unit ?? '—'}</td>
                        <td className="py-2 pr-4">{fmt(c.min)}</td>
                        <td className="py-2 pr-4">{fmt(c.max)}</td>
                        <td className="py-2">{fmt(c.distinct)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="mt-3 font-mono text-[11px] text-mute">
                materials/{d.file} · {d.rows} rows
              </p>
            </div>
          </Reveal>
        ))}
      {arrays.map((d) => (
        <Reveal key={d.id}>
          <div className={card}>
            <p className="eyebrow mb-4">{d.title}</p>
            <ul className="grid gap-2 font-mono text-xs sm:grid-cols-2">
              {Object.entries(d.arrays!).map(([k, a]) => (
                <li key={k}>
                  {k} <span className="text-mute">{a.value !== undefined ? `= ${a.value}` : `[${a.shape.join('×')}] ${a.dtype}`}</span>
                </li>
              ))}
            </ul>
            <p className="mt-3 font-mono text-[11px] text-mute">materials/{d.file} · NumPy arrays, not plotted</p>
          </div>
        </Reveal>
      ))}
    </div>
  );
}

function ExportButton({ dataset }: { dataset: DatasetProfile }) {
  const groups = dataset.groups ?? [];
  const [group, setGroup] = useState(groups[0] ?? 'all');
  const [busy, setBusy] = useState(false);
  return (
    <div className="flex items-center gap-2">
      {groups.length > 1 && (
        <select value={group} onChange={(e) => setGroup(e.target.value)} className="rounded-full border border-line bg-white px-3 py-1.5 font-mono text-xs outline-none" aria-label="Group to export">
          {groups.map((g) => (
            <option key={g}>{g}</option>
          ))}
        </select>
      )}
      <button
        className="btn-ghost !py-1.5 text-xs"
        disabled={busy}
        onClick={() => {
          setBusy(true);
          download(exportPath(dataset.id, group), `${dataset.id}_${group.replace(/\W+/g, '_')}.csv`).finally(() => setBusy(false));
        }}
      >
        {busy ? <Loader2 size={14} className="animate-spin" /> : <Download size={14} />} CSV
      </button>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------

function AnalysisTab({ ws }: { ws: Workspace }) {
  const sets = ws.datasets.filter((d) => d.analysis);
  const [i, setI] = useState(0);
  const ds = sets[Math.min(i, sets.length - 1)]!;
  return (
    <div className="space-y-4">
      {sets.length > 1 && (
        <div className="flex w-fit flex-wrap gap-1 rounded-full bg-canvas p-1">
          {sets.map((d, k) => (
            <button key={d.id} className={pill(d.id === ds.id)} onClick={() => setI(k)} title={d.analysis ?? undefined}>
              {d.title}
            </button>
          ))}
        </div>
      )}
      <AnalysisPanel key={ds.id} ds={ds} />
    </div>
  );
}

const PARAM_LABELS: Record<string, string> = {
  icrit: 'I_crit (A)',
  vd_lin: 'Vd,lin (V)',
  vd_sat: 'Vd,sat (V)',
  vds: 'Vds (V)',
  vread: 'V_read (V)',
  t_pulse: 'Pulse width (ns)',
  split: 'Split',
};

function AnalysisPanel({ ds }: { ds: DatasetProfile }) {
  const groups = ds.groups && ds.groups.length ? ds.groups : ['all'];
  const [group, setGroup] = useState(groups[0]!);
  const [params, setParams] = useState<Record<string, string>>({});
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [res, setRes] = useState<AnalysisResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let alive = true;
    setBusy(true);
    setError(null);
    workspaceApi
      .analysis(ds.id, group, params)
      .then((r) => {
        if (!alive) return;
        setRes(r);
        setDraft(Object.fromEntries(Object.entries(r.params).map(([k, v]) => [k, String(v)])));
      })
      .catch((e) => alive && setError(e instanceof Error ? e.message : 'Unavailable'))
      .finally(() => alive && setBusy(false));
    return () => {
      alive = false;
    };
  }, [ds.id, group, params]);

  const apply = () => setParams(draft);

  return (
    <Reveal>
      <div className={card}>
        <div className="flex flex-wrap items-end gap-3">
          {groups.length > 1 && (
            <label className="text-xs">
              <span className="mb-1 block text-mute">{ds.group_by?.join(', ')}</span>
              <select value={group} onChange={(e) => setGroup(e.target.value)} className="rounded-full border border-line bg-white px-3.5 py-2 font-mono font-semibold outline-none">
                {groups.map((g) => (
                  <option key={g}>{g}</option>
                ))}
              </select>
            </label>
          )}
          {res &&
            Object.keys(res.params).map((k) => {
              const opts = res.options[k];
              return (
                <label key={k} className="text-xs">
                  <span className="mb-1 block text-mute">{PARAM_LABELS[k] ?? k}</span>
                  {opts ? (
                    <select
                      value={draft[k] ?? ''}
                      onChange={(e) => {
                        const next = { ...draft, [k]: e.target.value };
                        setDraft(next);
                        setParams(next);
                      }}
                      className="rounded-full border border-line bg-white px-3.5 py-2 font-mono font-semibold outline-none"
                    >
                      {opts.map((o) => (
                        <option key={String(o)} value={String(o)}>
                          {String(o)}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <input
                      value={draft[k] ?? ''}
                      onChange={(e) => setDraft({ ...draft, [k]: e.target.value })}
                      onKeyDown={(e) => e.key === 'Enter' && apply()}
                      onBlur={apply}
                      inputMode="decimal"
                      className="w-32 rounded-full border border-line bg-white px-3.5 py-2 font-mono font-semibold outline-none focus:border-ink/40"
                    />
                  )}
                  {res.options[`${k}_range`] && (
                    <span className="mt-1 block font-mono text-[10px] text-mute">
                      {fmt(res.options[`${k}_range`]![0])} … {fmt(res.options[`${k}_range`]![1])}
                    </span>
                  )}
                </label>
              );
            })}
          {busy && <Loader2 size={16} className="mb-2.5 animate-spin text-mute" />}
          {res && (
            <button
              className="btn-ghost ml-auto !py-1.5 text-xs"
              onClick={() => saveBlob(new Blob([JSON.stringify(res, null, 2)], { type: 'application/json' }), `${res.dataset}_${res.method}.json`)}
            >
              <Download size={14} /> JSON
            </button>
          )}
        </div>
        {error && <p className="mt-5 rounded-2xl bg-sun-pale px-4 py-3 text-sm">{error}</p>}
        {res && (
          <>
            <div className="mt-6 overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-line text-left text-xs text-mute">
                    {res.table.columns.map((c) => (
                      <th key={c} className="py-2 pr-4 font-medium">
                        {c}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="font-mono text-[13px]">
                  {res.table.rows.map((r, k) => (
                    <tr key={k} className="border-b border-line/60">
                      {r.map((v, j) => (
                        <td key={j} className={'py-2.5 pr-4 ' + (j === 0 ? 'font-sans font-semibold' : '')}>
                          {fmt(v)}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {res.curves && (
              <div className="mt-6 grid gap-4 md:grid-cols-2">
                {res.curves.map((c) => (
                  <div key={c.name} className="h-[300px]">
                    <ResultChart title={c.name} xLabel={c.x} yLabel={c.name.replace(/ \(.*/, '')} series={[{ name: c.name, points: c.points }]} />
                  </div>
                ))}
              </div>
            )}
            <p className="mt-5 text-xs leading-relaxed text-mute">{res.definition}</p>
            <p className="mt-2 font-mono text-[11px] text-mute">
              {res.source} · materials/{ds.file}
            </p>
          </>
        )}
      </div>
    </Reveal>
  );
}

// ------------------------------------------------------------------------------------------------

function Md({ text }: { text: string }) {
  return (
    <div className="text-sm leading-relaxed [&_code]:rounded [&_code]:bg-canvas [&_code]:px-1 [&_code]:font-mono [&_code]:text-[12px] [&_h1]:hidden [&_h2]:hidden [&_h3]:mt-4 [&_h3]:font-semibold [&_li]:ml-5 [&_li]:list-disc [&_p]:my-2 [&_strong]:font-semibold [&_table]:my-3 [&_table]:text-xs [&_td]:border-b [&_td]:border-line [&_td]:py-1 [&_td]:pr-3 [&_th]:border-b [&_th]:border-line [&_th]:py-1 [&_th]:pr-3 [&_th]:text-left">
      <ReactMarkdown remarkPlugins={[remarkGfm, remarkMath]} rehypePlugins={[rehypeKatex]}>
        {text}
      </ReactMarkdown>
    </div>
  );
}

function ModelTab({ notebooks }: { notebooks: NotebookInfo[] }) {
  return (
    <div className="space-y-4">
      {notebooks.map((n) => (
        <Reveal key={n.path}>
          <div className={card}>
            <div className="flex flex-wrap items-baseline justify-between gap-3">
              <p className="text-xl font-semibold tracking-tight">{n.title}</p>
              <span className="font-mono text-xs text-mute">
                materials/{n.path}
                {n.parameter_counts.length ? ` · ${n.parameter_counts.map((p) => p.toLocaleString('en-US')).join(' / ')} parameters` : ''}
              </span>
            </div>
            <ul className="mt-6 divide-y divide-line border-y border-line">
              {n.sections.map((s, k) => (
                <Section key={s.locator + k} title={s.heading} meta={s.locator} defaultOpen={k === 0}>
                  <Md text={s.markdown} />
                </Section>
              ))}
            </ul>
          </div>
        </Reveal>
      ))}
    </div>
  );
}

function Section({ title, meta, defaultOpen, children }: { title: string; meta: string; defaultOpen?: boolean; children: React.ReactNode }) {
  const [open, setOpen] = useState(!!defaultOpen);
  return (
    <li>
      <button onClick={() => setOpen((o) => !o)} className="flex w-full items-center gap-3 py-3.5 text-left" aria-expanded={open}>
        <ChevronRight size={14} className={'shrink-0 text-mute transition-transform ' + (open ? 'rotate-90' : '')} />
        <span className="flex-1 text-sm font-semibold">{title}</span>
        <span className="font-mono text-[11px] text-mute">{meta}</span>
      </button>
      {open && <div className="pb-5 pl-7">{children}</div>}
    </li>
  );
}

// ------------------------------------------------------------------------------------------------

function TrainingTab({ notebooks }: { notebooks: NotebookInfo[] }) {
  const runs = notebooks.flatMap((n) => n.training.map((r) => ({ ...r, notebook: n.path })));
  const metrics = useMemo(() => {
    const m = new Set<string>();
    runs.forEach((r) => r.points.forEach((p) => Object.keys(p).forEach((k) => k !== 'epoch' && m.add(k))));
    return [...m];
  }, [runs]);
  const [metric, setMetric] = useState(metrics[0] ?? '');
  const [picked, setPicked] = useState<string[]>(() => runs.slice(0, 4).map((r) => r.label));
  const shown = runs.filter((r) => picked.includes(r.label) && r.points.some((p) => p[metric] !== undefined));
  const unit = runs.find((r) => r.units[metric])?.units[metric];
  return (
    <div className="grid gap-4 lg:grid-cols-12">
      <Reveal className="lg:col-span-8">
        <div className={card}>
          <div className="mb-5 flex flex-wrap gap-1 rounded-full bg-canvas p-1">
            {metrics.map((m) => (
              <button key={m} className={pill(m === metric)} onClick={() => setMetric(m)}>
                {m}
              </button>
            ))}
          </div>
          <div className="h-[360px]">
            <ResultChart
              title={`${metric} by epoch`}
              xLabel="Epoch"
              yLabel={unit ? `${metric} (${unit})` : metric}
              series={shown.map((r) => ({ name: r.label, points: r.points.filter((p) => p[metric] !== undefined).map((p) => [p.epoch, p[metric]!] as [number, number]) }))}
              logY={/mse|loss/i.test(metric)}
              emptyLabel="Select a run"
            />
          </div>
          <p className="mt-3 text-xs text-mute">Epoch lines the notebooks printed when they ran (only the logged epochs; full convergence curves are in Figures).</p>
        </div>
      </Reveal>
      <Reveal className="lg:col-span-4" delay={0.06}>
        <div className={card}>
          <p className="eyebrow mb-4">Runs</p>
          <ul className="space-y-2 text-sm">
            {runs.map((r) => {
              const last = r.points[r.points.length - 1];
              const on = picked.includes(r.label);
              return (
                <li key={r.label}>
                  <label className="flex cursor-pointer items-start gap-2.5">
                    <input type="checkbox" checked={on} onChange={() => setPicked(on ? picked.filter((p) => p !== r.label) : [...picked, r.label])} className="mt-1 accent-[#171717]" />
                    <span className="flex-1">
                      <span className="font-semibold">{r.label}</span>
                      <span className="block font-mono text-[11px] text-mute">
                        {last && last[metric] !== undefined ? `${metric} ${fmt(last[metric])} @ ${last.epoch}/${r.total_epochs}` : `${r.points.length} logged epochs`} · {r.locator}
                      </span>
                    </span>
                  </label>
                </li>
              );
            })}
          </ul>
        </div>
      </Reveal>
    </div>
  );
}

function ResultsTab({ notebooks }: { notebooks: NotebookInfo[] }) {
  return (
    <div className="space-y-4">
      {notebooks.map((n) => (
        <Reveal key={n.path}>
          <div className={card}>
            <p className="eyebrow mb-2">{n.path}</p>
            <p className="mb-4 text-xs text-mute">Printed by the notebook when it was run.</p>
            <ul className="divide-y divide-line border-y border-line">
              {n.outputs.map((o, k) => (
                <Section key={o.locator + k} title={o.heading} meta={o.locator}>
                  <pre className="max-h-[420px] overflow-auto rounded-2xl bg-canvas p-4 font-mono text-[11.5px] leading-relaxed whitespace-pre">{o.text}</pre>
                </Section>
              ))}
            </ul>
          </div>
        </Reveal>
      ))}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------

function useImage(path: string) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let u: string | null = null;
    let alive = true;
    fetchBlob(path)
      .then((b) => {
        u = URL.createObjectURL(b);
        if (alive) setUrl(u);
      })
      .catch(() => alive && setFailed(true));
    return () => {
      alive = false;
      if (u) URL.revokeObjectURL(u);
    };
  }, [path]);
  return { url, failed };
}

function Figure({ f, onOpen }: { f: FigureInfo; onOpen: (url: string) => void }) {
  const { url, failed } = useImage(figurePath(f.id));
  return (
    <figure className="flex flex-col rounded-[28px] border border-line bg-white p-4">
      <button className="grid min-h-[200px] flex-1 place-items-center overflow-hidden rounded-2xl bg-canvas" onClick={() => url && onOpen(url)} aria-label={`Enlarge ${f.caption}`}>
        {url ? <img src={url} alt={f.caption} className="max-h-[340px] w-full object-contain" loading="lazy" /> : failed ? <span className="text-xs text-mute">Image unavailable</span> : <Loader2 size={16} className="animate-spin text-mute" />}
      </button>
      <figcaption className="mt-3 px-1">
        <span className="block text-sm font-semibold">{f.caption}</span>
        <span className="font-mono text-[11px] text-mute">
          {f.path} · {f.locator}
        </span>
      </figcaption>
    </figure>
  );
}

function FiguresTab({ figures }: { figures: FigureInfo[] }) {
  const [open, setOpen] = useState<string | null>(null);
  return (
    <>
      <div className="grid gap-4 md:grid-cols-2">
        {figures.map((f) => (
          <Reveal key={f.id}>
            <Figure f={f} onOpen={setOpen} />
          </Reveal>
        ))}
      </div>
      {open && (
        <div className="fixed inset-0 z-[80] grid place-items-center bg-ink/70 p-4" onClick={() => setOpen(null)} role="dialog" aria-modal="true">
          <button className="absolute top-5 right-5 grid h-10 w-10 place-items-center rounded-full bg-white" aria-label="Close" onClick={() => setOpen(null)}>
            <X size={18} />
          </button>
          <img src={open} alt="" className="max-h-[90vh] max-w-[95vw] rounded-2xl bg-white object-contain" />
        </div>
      )}
    </>
  );
}
