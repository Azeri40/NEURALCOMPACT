import { useState, useMemo, useEffect } from 'react';
import { Download } from 'lucide-react';
import { file, label, type Run } from '../lab';
import { api } from '../api/client';
import { CopyButton, useText } from './Notebook';
import type { Series } from '../components/ResultChart';
import { profiles } from './profiles';
const fields: Record<string, string> = {
  V: 'Applied voltage · V',
  I: 'Terminal current · A',
  W: 'Device width · m',
  Vgs: 'Gate to source · V',
  Vds: 'Drain to source · V',
  Ids: 'Drain current · A',
  Cgg: 'Gate capacitance · F',
  instance: 'Device and operating point',
  node: 'Process node label',
  corner: 'Process corner (typical, slow or fast)',
  temp_C: 'Temperature · °C',
  L_nm: 'Channel length · nm',
  W_or_Nfin: 'Width in nm or fin count',
  device_id: 'Geometry identifier',
  lg_nm: 'Gate length · nm',
  r_nw_nm: 'Wire radius · nm',
  tox_nm: 'Oxide thickness · nm',
  die: 'Die identifier',
  sweep_type: 'Transfer or output sweep',
  W_um: 'Width · µm',
  L_um: 'Length · µm',
  eps_r: 'Relative permittivity',
  P_uC_cm2: 'Polarization · µC/cm²',
  freq_Hz: 'Drive frequency · Hz',
  time_s: 'Time · s',
  area_m2: 'Electrode area · m²',
  thickness_m: 'Film thickness · m',
  D_nm: 'Junction diameter · nm',
  T_K: 'Temperature · K',
  Ic0_uA: 'Critical current · µA',
  I_uA: 'Write current · µA',
  I_ratio: 'Write / critical current',
  t_ns: 'Time · ns',
  mx: 'Magnetization, x component',
  my: 'Magnetization, y component',
  mz: 'Magnetization, z component',
  R_ohm: 'Resistance · Ω',
  Delta: 'Thermal stability factor',
  trial: 'Trial index',
  t_sw_ns: 'Switching time · ns',
  switched: 'Switch flag (1 = switched)',
  pa_device: 'Amplifier capture',
  split: 'Train or test partition',
  sample_idx: 'Sample index',
  I_in: 'Input in-phase amplitude',
  Q_in: 'Input quadrature amplitude',
  I_out: 'Output in-phase amplitude',
  Q_out: 'Output quadrature amplitude',
};
const groupBy: Record<string, string[]> = {
  gaa: ['device_id', 'Vds'],
  mosfet_45nm: ['instance', 'Vds'],
  tft: ['die', 'L_um', 'sweep_type'],
  reram: ['W'],
  feram: ['freq_Hz'],
  mtj: ['D_nm', 'I_ratio', 'T_K'],
  gan_rf: ['pa_device', 'split'],
};
const format = (x: number) => String(+x.toPrecision(5));
export function Dataset({ id, files }: { id: string; files: string[] }) {
  const [selected, set] = useState(files[0]);
  const url = '/api/lab/templates/' + id + '/' + encodeURIComponent(selected);
  const { text, error } = useText(url);
  return (
    <section className="rounded-3xl border border-line bg-white p-5 md:p-8">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h2 className="text-2xl font-bold tracking-tight">Dataset explorer</h2>
        <a className="btn-ghost" download href={url}>
          <Download size={15} /> Download CSV
        </a>
      </div>
      <p className="my-3 text-sm text-mute">
        Project data · {profiles[id].source}. Keep column names, units and row order when retraining.{' '}
        {id === 'mtj' ? 'Attach both files together to replace both inputs.' : ''}
      </p>
      <div className="mb-4 flex flex-wrap gap-2">
        {files.map((n) => (
          <button
            key={n}
            className={
              'min-w-0 break-all rounded-xl px-3 py-2 text-left font-mono text-xs ' +
              (n === selected ? 'bg-lime-soft' : 'bg-canvas')
            }
            onClick={() => set(n)}
          >
            {n}
          </button>
        ))}
      </div>
      {error ? 'Could not load the CSV.' : text ? <Rows key={selected} text={text} id={id} /> : 'Reading data…'}
    </section>
  );
}
function Rows({ text, id }: { text: string; id: string }) {
  // The registered project CSVs contain simple numeric fields and unquoted categorical labels.
  const [columns, ...rows] = useMemo(
    () =>
      text
        .trim()
        .split(/\r?\n/)
        .map((row) => row.split(',')),
    [text],
  );
  const [query, set] = useState<Record<string, string>>({});
  const [page, to] = useState(0);
  const [signal, change] = useState(
    ['Ids', 'P_uC_cm2', 'R_ohm', 't_sw_ns', 'I', 'I_out'].find((f) => columns.includes(f)) ?? columns[0],
  );
  const filtered = useMemo(
    () => rows.filter((r) => Object.entries(query).every(([k, v]) => !v || r[columns.indexOf(k)] === v)),
    [text, query],
  );
  const n = filtered.length;
  const show = filtered.slice(page * 8, page * 8 + 8);
  const j = columns.indexOf(signal);
  const values = useMemo(() => filtered.map((r) => Number(r[j])), [filtered, j]);
  const mini = useMemo(() => {
    const max = values.reduce((a, b) => Math.max(a, b), -Infinity),
      min = values.reduce((a, b) => Math.min(a, b), Infinity);
    const step = Math.max(1, Math.ceil(n / 600));
    const line = values
      .flatMap((v, i) =>
        i % step === 0 || i === n - 1
          ? [(i * 600) / Math.max(n - 1, 1) + ',' + (80 - (75 * (v - min)) / (max - min || 1))]
          : [],
      )
      .join(' ');
    return { max, min, step, line };
  }, [values]);
  return (
    <>
      <div className="flex flex-wrap items-end gap-3">
        {groupBy[id].map((k) => (
          <label key={k} className="text-xs font-semibold">
            {k}
            <select
              className="field mt-1"
              value={query[k] || ''}
              onChange={(e) => {
                set({ ...query, [k]: e.target.value });
                to(0);
              }}
            >
              <option value="">All</option>
              {[...new Set(rows.map((r) => r[columns.indexOf(k)]))].map((v) => (
                <option key={v}>{v}</option>
              ))}
            </select>
          </label>
        ))}
        <label className="text-xs font-semibold">
          Signal
          <select className="field mt-1" value={signal} onChange={(e) => change(e.target.value)}>
            {columns
              .filter((_, k) => Number.isFinite(+rows[0][k]))
              .map((k) => (
                <option key={k}>{k}</option>
              ))}
          </select>
        </label>
        <button
          className="btn-ghost"
          onClick={() => {
            set({});
            to(0);
          }}
        >
          Reset filters
        </button>
      </div>
      {n > 0 && (
        <div className="my-4 rounded-2xl bg-canvas p-4 text-sm">
          <p className="flex flex-wrap justify-between gap-1">
            <strong>{fields[signal]} </strong>
            <span className="font-mono">
              {format(mini.min)} to {format(mini.max)}
            </span>
          </p>
          <svg
            className="my-2 h-24 w-full"
            aria-label={signal + ' by filtered row'}
            role="img"
            viewBox="0 0 600 85"
            preserveAspectRatio="none"
          >
            <polyline
              fill="none"
              stroke="#23745d"
              strokeWidth="1.4"
              vectorEffect="non-scaling-stroke"
              points={mini.line}
            />
          </svg>
          <p className="text-xs text-mute">
            Filtered row order ·{' '}
            {mini.step > 1 ? 'Preview sampled every ' + mini.step + ' rows' : 'All matching rows'} · Range uses all
            matching values
          </p>
        </div>
      )}
      <div className="my-4 overflow-x-auto">
        <table className="w-full text-left font-mono text-xs">
          <thead>
            <tr>
              {columns.map((k) => (
                <th key={k} className="p-2 align-top">
                  {k}
                  <span className="mt-1 block min-w-24 font-sans font-normal text-mute">
                    {id === 'reram' && k === 'I' ? 'Current magnitude · A' : fields[k]}
                  </span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {show.map((r, i) => (
              <tr key={i} className="border-t border-line">
                {r.map((v, x) => (
                  <td key={x} className={'whitespace-nowrap p-2 ' + (x === j ? 'bg-lime-soft/40' : '')}>
                    {v}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="flex flex-wrap items-center gap-4 text-sm">
        <span className="mr-auto">
          {n ? page * 8 + 1 + '–' + (page * 8 + show.length) + ' of ' + n.toLocaleString() : 'No matching rows'} ·{' '}
          {rows.length.toLocaleString()} total
        </span>
        <button className="btn-ghost" disabled={!page} onClick={() => to(page - 1)}>
          Previous
        </button>
        <button className="btn-ghost" disabled={(page + 1) * 8 >= n} onClick={() => to(page + 1)}>
          Next
        </button>
      </div>
    </>
  );
}
type Chart = { title: string; xLabel: string; yLabel: string; series: Series[] };
type Response = { charts?: Chart[]; report?: { passed: boolean }; state: string };
function usePlots(r: Run, name: string) {
  const url = '/api/lab/simulate/' + r.id + '/' + encodeURIComponent(name);
  const [data, set] = useState<{ url: string; charts: Chart[] }>();
  useEffect(() => {
    let live = true;
    let timer: number;
    async function fetchPlots() {
      try {
        const result = await api<Response>(url);
        if (!live) return;
        if (['running', 'queued'].includes(result.state)) timer = window.setTimeout(fetchPlots, 1800);
        else set({ url, charts: result.report?.passed ? (result.charts ?? []) : [] });
      } catch {
        if (live) set({ url, charts: [] });
      }
    }
    if (name) void fetchPlots();
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [url, r.spice?.[name]?.passed]);
  return data?.url === url ? data.charts : null;
}
export function Compare({ base, run }: { base: Run; run: Run }) {
  const names = run.files?.filter((n) => n.endsWith('.va') && base.files?.includes(n)) ?? [];
  const [model, choose] = useState(names.find((n) => /base|W5nm|f100Hz|A1_L20|_APA200/.test(n)) ?? names[0] ?? '');
  const original = usePlots(base, model),
    retrained = usePlots(run, model);
  return (
    <div className="min-w-0 rounded-3xl border border-line bg-white p-5 md:p-7">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h2 className="text-2xl font-bold tracking-tight">Original vs retrained</h2>
        {model && (
          <select
            aria-label="Comparison variant"
            className="field w-auto max-w-full"
            value={model}
            onChange={(e) => choose(e.target.value)}
          >
            {names.map((n) => (
              <option key={n}>{n}</option>
            ))}
          </select>
        )}
      </div>
      <p className="my-3 text-sm text-mute">
        {label(base)} vs {label(run)} · Saved ngspice traces for the same device variant.{' '}
        {['gan_rf', 'reram', 'feram'].includes(run.device)
          ? 'Samples follow each run’s input order. Different input waves can also change outputs.'
          : ''}
      </p>
      {!model ? (
        'No matching variants.'
      ) : !original || !retrained ? (
        'Loading traces…'
      ) : !original.length || !retrained.length ? (
        'Both runs need verified simulator traces. Open Verilog-A to check this variant.'
      ) : (
        <Overlay key={model} first={original} second={retrained} />
      )}
    </div>
  );
}
function Overlay({ first, second }: { first: Chart[]; second: Chart[] }) {
  const [idx, set] = useState(0);
  const [which, pick] = useState(-1);
  const [cursor, move] = useState(1);
  const chart = first[idx],
    s = chart.series[which < 0 ? chart.series.length - 1 : which];
  const match = second.find((t) => t.title === chart.title)?.series.find((t) => t.name === s.name);
  if (!match) return <p>The recorded signals do not match.</p>;
  const both = [s.points, match.points];
  const xs = both.flat().map((p) => p[0]),
    ys = both.flat().map((p) => p[1]);
  const lo = Math.min(...xs),
    hi = Math.max(...xs);
  const ymin = Math.min(...ys),
    ymax = Math.max(...ys);
  const pad = Math.max(Math.abs(ymax) * 1e-7, (ymax - ymin) * 0.08, 1e-20);
  const x = (v: number) => 70 + (610 * (v - lo)) / (hi - lo || 1);
  const y = (v: number) => 240 - (214 * (v - ymin + pad)) / (ymax - ymin + 2 * pad);
  const colors = ['#3a51b7', '#008360'];
  const pos = lo + cursor * (hi - lo);
  const nearest = both.map((points) =>
    points.reduce((p, q) => (Math.abs(q[0] - pos) < Math.abs(p[0] - pos) ? q : p)),
  );
  const delta = nearest[1][1] - nearest[0][1];
  const same = Math.abs(nearest[0][0] - nearest[1][0]) < 1e-8;
  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        {first.map((c, i) => (
          <button
            key={c.title}
            aria-pressed={idx === i}
            className={'rounded-full px-4 py-2 text-xs font-semibold ' + (idx === i ? 'bg-lime' : 'bg-canvas')}
            onClick={() => {
              set(i);
              pick(-1);
              move(1);
            }}
          >
            {c.title}
          </button>
        ))}
        {chart.series.length > 1 && (
          <label className="ml-auto text-sm">
            {idx === 0 && chart.title.startsWith('Drain') ? 'Drain bias' : 'Signal'}{' '}
            <select
              aria-label="Signal or bias"
              value={s.name}
              className="rounded-xl border border-line p-2"
              onChange={(e) => pick(e.target.selectedIndex)}
            >
              {chart.series.map((q) => (
                <option key={q.name}>{q.name}</option>
              ))}
            </select>
          </label>
        )}
      </div>
      <svg
        className="mt-5 w-full cursor-crosshair"
        viewBox="0 0 710 290"
        role="img"
        aria-label={chart.title + ' original and retrained'}
        onPointerMove={(e) => {
          const r = e.currentTarget.getBoundingClientRect();
          move(Math.max(0, Math.min(1, (((e.clientX - r.left) / r.width) * 710 - 70) / 610)));
        }}
      >
        <g fill="#525857" fontSize="12">
          <text x="70" y="14">
            {chart.yLabel}
          </text>
          <text x="375" y="286" textAnchor="middle">
            {chart.xLabel}
          </text>
          {[0, 1, 2, 3, 4].map((i) => {
            const v = ymin - pad + ((ymax - ymin + 2 * pad) * i) / 4,
              u = lo + ((hi - lo) * i) / 4;
            return (
              <g key={i}>
                <path d={'M70 ' + y(v) + 'H680'} stroke="#e7e7e1" />
                <text x="63" y={y(v) + 4} textAnchor="end">
                  {+v.toPrecision(3)}
                </text>
                <text x={x(u)} y="261" textAnchor="middle">
                  {+u.toPrecision(4)}
                </text>
              </g>
            );
          })}
        </g>
        {both.map((pts, i) => (
          <polyline
            key={i}
            stroke={colors[i]}
            strokeWidth="2"
            fill="none"
            points={pts.map(([a, b]) => x(a) + ',' + y(b)).join(' ')}
            strokeDasharray={i ? '6 3' : undefined}
          />
        ))}
        <path d={'M' + x(pos) + ' 26V240'} stroke="#777" strokeDasharray="3 3" />
        {nearest.map(([a, b], i) => (
          <circle key={i} cx={x(a)} cy={y(b)} r={4} fill={colors[i]} />
        ))}
      </svg>
      <input
        className="w-full accent-ink"
        type="range"
        aria-label="Trace cursor"
        min={0}
        max={1000}
        value={Math.round(cursor * 1000)}
        onChange={(e) => move(+e.target.value / 1000)}
      />
      <div className="mt-4 grid gap-3 sm:grid-cols-3">
        {nearest.map(([a, b], i) => (
          <div className="rounded-2xl bg-canvas p-4" key={i}>
            <b className="text-sm" style={{ color: colors[i] }}>
              {i ? '┄ Retrained' : '━ Original'}
            </b>
            <p className="font-mono text-lg">{format(b)}</p>
            <p className="text-xs text-mute">
              {chart.xLabel} · {format(a)}
            </p>
          </div>
        ))}
        <div className="rounded-2xl bg-ink p-4 text-white">
          <b className="text-sm text-lime">{same ? 'Difference' : 'Nearest samples'}</b>
          <p className="font-mono text-lg">{same ? format(delta) : 'Distinct times'}</p>
          <p className="text-xs">
            {same && nearest[0][1] !== 0
              ? ((delta / Math.abs(nearest[0][1])) * 100).toFixed(2) + '% of original magnitude'
              : chart.yLabel}
          </p>
        </div>
      </div>
    </>
  );
}
export function Source({ run, name }: { run: Run; name: string }) {
  const { text, error } = useText(name ? file(run, name) : '');
  return (
    <section className="rounded-3xl border border-line bg-white p-5">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h2 className="break-all font-mono text-sm">{name}</h2>
        {text && <CopyButton text={text} />}
      </div>
      <pre className="max-h-[55vh] overflow-auto rounded-xl bg-ink p-5 text-xs leading-relaxed text-white">
        {error ? 'Source unavailable.' : text || 'Opening source…'}
      </pre>
    </section>
  );
}
