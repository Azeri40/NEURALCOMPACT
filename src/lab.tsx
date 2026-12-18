import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Download, ArrowUpRight } from 'lucide-react';
import { api } from './api/client';

export const templates: Record<string, [string, string, string, string, string, string]> = {
  gaa: [
    'GAA-FET',
    'PiMLP',
    'The gate surrounds a silicon nanowire. Changing the radius or oxide thickness alters how strongly the gate controls drain current.',
    '15 nm gate · 3 nm radius · 1 nm oxide',
    'd, g, s',
    'Sweep gate and drain voltage across the TCAD grid. Check zero drain bias and reverse bias separately.',
  ],
  mosfet_45nm: [
    '45 nm CMOS',
    'PiMLP',
    'A planar MOSFET model fits drain current and gate capacitance together. Transfer runs vary technology node, process corner and temperature.',
    '45 nm · typical corner · 25 °C',
    'd, g, s',
    'Compare DC current and small-signal capacitance separately at the selected corner.',
  ],
  tft: [
    'Oxide TFT',
    'PiMLP',
    'A thin semiconductor film carries current between two contacts. Transfer and output sweeps probe the effect of channel length and die variation.',
    'Die A1 · 20 µm channel',
    'd, g, s',
    'Use the selected channel length. Compare transfer and output sweeps at matching bias points.',
  ],
  reram: [
    'ReRAM',
    'PiRNN',
    'A conductive filament changes the resistance of an oxide layer. The recurrent model follows the order of a bipolar voltage sweep to reproduce hysteresis.',
    '5 nm width · bipolar sweep',
    'p, n',
    'Preserve the bipolar sweep order and the previous sample state.',
  ],
  feram: [
    'FeRAM',
    'PiGRU',
    'Polarization persists in a ferroelectric capacitor after the applied field is removed. The GRU couples polarization change to switching current.',
    'HfO₂ · 100 Hz drive',
    'p, n',
    'Use a sweep at the selected frequency and compare polarization loops and switching current.',
  ],
  mtj: [
    'MTJ',
    'Neural ODE + flow',
    'Two magnetic layers separated by a tunnel barrier encode resistance. A neural ODE follows magnetization while a separate flow estimates switching times.',
    '40 nm · 300 K',
    'p, n',
    'Apply current pulses and compare resistance trajectories. The export covers the deterministic ODE only.',
  ],
  gan_rf: [
    'GaN RF PA',
    'TCN + FNO',
    'A power amplifier distorts amplitude and phase. Temporal and spectral models learn the complex baseband response from in-phase and quadrature samples.',
    'APA · 200 MHz bandwidth',
    'i_in, q_in, i_out, q_out',
    'The TCN test uses the first 128 complex test samples in capture order. It does not cover the FNO.',
  ],
};
export interface Run {
  id: string;
  device: string;
  created: string;
  status: string;
  seconds?: number;
  error?: string;
  inputs: { name: string; rows: number; source: string; sha256: string }[];
  transfers?: Record<string, Record<string, number>>;
  files?: string[];
  metrics?: Record<string, number>;
  spice?: Record<string, { passed: boolean; bench: string; errors?: Record<string, number>; limit: number }>;
}
type Catalog = { devices: Record<string, { book: string; data: Record<string, string[]> }>; runs: Run[] };
export function useLab() {
  const [lab, set] = useState<Catalog>();
  const [error, fail] = useState(false);
  useEffect(() => {
    let live = true;
    const refresh = () =>
      api<Catalog>('/api/lab')
        .then((x) => {
          if (live) {
            set(x);
            fail(false);
          }
        })
        .catch(() => live && fail(true));
    refresh();
    const timer = setInterval(refresh, 5000);
    return () => {
      live = false;
      clearInterval(timer);
    };
  }, []);
  return { lab, error };
}
export const file = (r: Run, n: string) => '/api/lab/runs/' + r.id + '/' + encodeURIComponent(n);
export const uploaded = (r: Run) => r.inputs.some((i) => i.source === 'upload');
export const label = (r: Run) =>
  (uploaded(r) ? 'Upload' : 'Project') + ' · ' + new Date(r.created).toLocaleString();
export function Exports({ run, onVariant }: { run: Run; onVariant?: (name: string) => void }) {
  const [sel, set] = useState('');
  const files = run.files?.filter((f) => f.endsWith('.va')) ?? [];
  const name = files.includes(sel)
    ? sel
    : (files.find((f) => /base|W5nm|f100Hz|A1_L20|_APA200/.test(f)) ?? files[0]);
  useEffect(() => {
    if (name) onVariant?.(name);
    if (name && window.location.hash === '#exports') document.getElementById('exports')?.scrollIntoView();
  }, [run.id, name]);
  if (!name) return null;
  const report = run.spice?.[name];
  const sampled = report?.bench === 'Sampled operating points';
  const [, , , , pins, guide] = templates[run.device];
  return (
    <div id="exports" className="scroll-mt-24 rounded-3xl bg-ink p-6 text-white sm:p-8">
      <p className="eyebrow text-lime">Circuit integration · {run.id.slice(0, 8)}</p>
      <div className="my-5 flex flex-wrap gap-3">
        <select
          aria-label="Verilog-A variant"
          className="min-w-0 max-w-full rounded-xl bg-white p-3 font-mono text-sm text-ink"
          value={name}
          onChange={(e) => set(e.target.value)}
        >
          {files.map((f) => (
            <option key={f}>{f}</option>
          ))}
        </select>
        <a className="btn-lime" href={file(run, name)} download>
          <Download size={16} />
          Export Verilog-A
        </a>
        <Link
          className="btn border border-white/30 text-white hover:bg-white/10"
          to={'/lab?run=' + run.id + '&model=' + encodeURIComponent(name)}
        >
          Simulate in Lab ↗
        </Link>
      </div>
      {report?.passed ? (
        <div className="mb-6 space-y-3 rounded-2xl bg-white/10 p-5">
          <p className="font-semibold text-lime">OpenVAF + ngspice · passed</p>
          <p>
            {report.bench} · Peak-normalized error ≤ {report.limit.toExponential(0)}
          </p>
          <div className="flex flex-wrap gap-x-5 gap-y-2 font-mono text-sm">
            {Object.entries(report.errors ?? {}).map(([key, value]) => (
              <span key={key}>
                {key} {value.toExponential(3)}
              </span>
            ))}
          </div>
          {sampled && (
            <p>
              Use the companion deck to advance state once per sample. A standalone transient will not update the
              network.
            </p>
          )}
          <div className="flex flex-wrap gap-4">
            <a className="font-semibold underline" href={file(run, name.replace(/\.va$/, '.zip'))} download>
              Download source + test decks
            </a>
            <a className="underline" href={file(run, name.replace(/\.va$/, '.json'))} download>
              Parity report
            </a>
          </div>
        </div>
      ) : (
        <p className="mb-5 text-sun">
          {report
            ? 'SPICE verification failed.'
            : 'Original notebook source · no completed SPICE check available.'}
        </p>
      )}
      <details>
        <summary className="cursor-pointer font-semibold">Simulator guide</summary>
        <ol className="mt-4 list-decimal space-y-3 pl-5 text-sm leading-relaxed text-white/80">
          {report?.passed && (
            <li>
              Extract the ZIP and run <code>sh run.sh</code> from that directory with OpenVAF and ngspice on your
              PATH. The script creates a fresh simulation folder.
            </li>
          )}
          <li>
            Module <code>{name.slice(0, -3)}</code> uses ports <code>({pins})</code> in this order.
          </li>
          <li>{guide}</li>
          {sampled && (
            <li>
              The .cir file contains the sampled input waveform. Each operating point reads the last committed
              state. FeRAM reports interval current, averaged over adjacent intervals for comparison with the
              notebook.
            </li>
          )}
          <li>
            These checks cover the supplied test conditions. Verify stability in your target circuit separately.
          </li>
        </ol>
      </details>
    </div>
  );
}
export function Results({ run, base, showExport = true }: { run: Run; base?: Run; showExport?: boolean }) {
  const plots = run.files?.filter((n) => n.endsWith('.png')) ?? [];
  const [index, choose] = useState(0);
  const image = plots[index] ?? plots[0];
  return (
    <div className="min-w-0 space-y-6">
      <div className="rounded-3xl border border-line bg-white p-6 sm:p-8">
        <p className="eyebrow">
          {label(run)} · {run.status} {run.seconds && '· ' + run.seconds + ' s'}
        </p>
        <h2 className="mt-3 text-3xl font-semibold tracking-tight">
          {templates[run.device][0]} · {templates[run.device][3]}
        </h2>
        <div className="my-4 space-y-1 font-mono text-xs break-all text-mute">
          {run.inputs.map((i) => (
            <p title={i.sha256} key={i.name}>
              {i.source} / {i.name} · {i.rows.toLocaleString()} rows · {i.sha256.slice(0, 10)}
            </p>
          ))}
        </div>
        {run.error && <p role="alert">{run.error}</p>}
        {run.metrics && (
          <>
            <p className="mb-3 text-sm">
              Notebook test scores for the base device. See the executed notebook for transfer runs and split
              details.
            </p>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {Object.entries(run.metrics).map(([k, v]) => (
                <div className="rounded-2xl bg-canvas p-4" key={k}>
                  <p className="text-xs break-words text-mute">{k.replaceAll('_', ' ')}</p>
                  <strong className="mt-2 block font-mono text-2xl">{+v.toPrecision(6)}</strong>
                  {base?.metrics?.[k] != null && base.id !== run.id && (
                    <p className="text-sm text-mute">Project {+base.metrics[k].toPrecision(6)}</p>
                  )}
                </div>
              ))}
            </div>
            {run.transfers && (
              <details className="mt-5">
                <summary className="cursor-pointer font-semibold">
                  Transfer benchmarks · {Object.keys(run.transfers).length} targets
                </summary>
                <p className="my-3 text-sm text-mute">
                  {
                    {
                      gaa: 'Gate length, radius, oxide thickness (nm)',
                      mosfet_45nm: 'Node, corner and temperature',
                      tft: 'Die and channel length (µm)',
                      reram: 'Width (nm)',
                      feram: 'Frequency (Hz)',
                      gan_rf: 'Target amplifier',
                      mtj: 'Flow model · diameter (nm) and temperature (K)',
                    }[run.device]
                  }
                </p>
                <div className="overflow-auto">
                  <table className="w-full text-left font-mono text-xs">
                    <thead>
                      <tr>
                        <th>Target</th>
                        {Object.keys(Object.values(run.transfers)[0] ?? {}).map((k) => (
                          <th className="p-2" key={k}>
                            {k}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {Object.entries(run.transfers).map(([target, values]) => (
                        <tr key={target} className="border-t border-line">
                          <td className="whitespace-nowrap">{target}</td>
                          {Object.entries(values).map(([k, v]) => (
                            <td key={k} className="p-2">
                              {+v.toPrecision(5)}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </details>
            )}
            <div className="mt-5 flex flex-wrap gap-3">
              {['executed.ipynb', 'record.json'].map((n) => (
                <a className="btn-ghost" key={n} href={file(run, n)} download>
                  <Download size={15} />
                  {n}
                </a>
              ))}
            </div>
          </>
        )}
      </div>
      {image && (
        <div className="rounded-3xl border border-line bg-white p-4">
          <div className="mb-4 flex flex-wrap gap-2">
            {plots.map((n, i) => (
              <button key={n} className={n === image ? 'btn-ink' : 'btn-ghost'} onClick={() => choose(i)}>
                Figure {i + 1}
              </button>
            ))}
          </div>
          <a href={file(run, image)} target="_blank" rel="noreferrer">
            <img className="w-full" src={file(run, image)} alt={templates[run.device][0] + ' notebook ' + image} />
          </a>
        </div>
      )}
      {showExport && <Exports run={run} />}
    </div>
  );
}
export function Gallery() {
  return (
    <div className="grid gap-5 md:grid-cols-2 lg:grid-cols-3">
      {Object.entries(templates).map(([key, [title, model]], i) => (
        <Link
          key={key}
          to={'/devices/' + key}
          className="group overflow-hidden rounded-3xl border border-line bg-white transition-shadow hover:shadow-lg"
        >
          <Diagram id={key} />
          <div className="flex items-center justify-between p-6">
            <div>
              <p className="eyebrow">
                0{i + 1} / {model}
              </p>
              <h2 className="mt-2 text-3xl font-semibold tracking-tight">{title}</h2>
            </div>
            <ArrowUpRight className="transition-transform group-hover:rotate-45" />
          </div>
        </Link>
      ))}
    </div>
  );
}

const palettes = ['#eaf59c', '#d2edf8', '#fff0bd', '#ffddca', '#e3defc', '#cdeee3', '#e5e8f0'];
export function Diagram({ id }: { id: string }) {
  const memory = ['mtj', 'reram', 'feram'].includes(id);
  const accent = '#e2fa53',
    metal = '#758896',
    ox = '#b7e3ed',
    gold = '#f4bc50';
  function block(x: number, y: number, w: number, h: number, c: string, d = 44) {
    return (
      <g stroke="#152733" strokeWidth="1.15" strokeLinejoin="round">
        <path fill={c} d={`M${x} ${y}l${d} ${-d / 2}h${w}l${-d} ${d / 2}z`} />
        <path fill={c} d={`M${x} ${y}h${w}v${h}h-${w}z`} />
        <path fill={c} d={`M${x + w} ${y}l${d} ${-d / 2}v${h}l-${d} ${d / 2}z`} />
        <path
          fill="#0d2339"
          stroke="none"
          opacity=".28"
          d={`M${x + w} ${y}l${d} ${-d / 2}v${h}l-${d} ${d / 2}z`}
        />
        <path
          fill="white"
          stroke="none"
          opacity=".35"
          d={`M${x + 2} ${y - 1}l${d - 1} ${-d / 2 + 2}h${w - 5}l${-d + 1} ${d / 2 - 2}z`}
        />
      </g>
    );
  }
  return (
    <svg
      role="img"
      aria-label={templates[id][0] + ' conceptual structure'}
      viewBox="0 0 420 248"
      className="w-full"
      style={{ background: palettes[Object.keys(templates).indexOf(id)] }}
    >
      <g opacity=".18" stroke="#647275">
        {Array.from({ length: 21 }, (_, i) => (
          <path key={i} d={`M${i * 42 - 440} 248l496 -248 M0 ${i * 21 - 80}h420`} />
        ))}
      </g>
      <ellipse cx="217" cy="198" rx={memory ? 97 : 145} ry="13" opacity=".09" />
      {memory ? (
        <g>
          {block(112, 181, 152, 20, metal)}
          {block(112, 146, 152, 23, id === 'mtj' ? gold : ox)}
          {block(112, 112, 152, 21, id === 'mtj' ? ox : accent)}
          {block(112, 76, 152, 24, id === 'mtj' ? accent : ox)}
          {block(112, 46, 152, 18, metal)}
          <g fill="#193347" fontSize="17" fontWeight="bold" textAnchor="middle">
            <text x="187" y="94">
              {id === 'mtj' ? '→ → →' : id === 'feram' ? '↑ ↓ ↑ ↑ ↓' : '−  −  −'}
            </text>
            <text x="187" y="164">
              {id === 'mtj' ? '← ← ←' : id === 'feram' ? '↓ ↑ ↑ ↓ ↑' : '+  +  +'}
            </text>
          </g>
          {id === 'reram' && (
            <path
              d="M210 65l-19 25 20 22-16 19 11 26-7 23"
              fill="none"
              stroke="#dd6b39"
              strokeDasharray="2 8"
              strokeLinecap="round"
              strokeWidth="7"
            />
          )}
        </g>
      ) : (
        <g>
          {block(60, 165, 250, 35, metal, 50)}
          {id === 'gaa' ? (
            <>
              {block(60, 78, 47, 86, ox, 50)}
              {block(263, 78, 47, 86, ox, 50)}
              {block(149, 62, 72, 103, gold, 62)}
              {[84, 112, 140].map((y) => (
                <g key={y}>{block(99, y, 170, 10, accent, 18)}</g>
              ))}
              {block(149, 68, 72, 102, gold, 9)}
            </>
          ) : (
            <>
              {block(60, 144, 250, 21, ox, 50)}
              {block(60, 131, 250, 13, accent, 50)}
              {block(62, 98, 55, 33, gold, 46)}
              {block(253, 98, 55, 33, gold, 46)}
              {id === 'gan_rf' ? (
                <>
                  {[133, 169, 205].map((x) => (
                    <g key={x}>{block(x, 79, 18, 52, metal, 45)}</g>
                  ))}
                </>
              ) : (
                <>
                  {block(133, 115, 104, 16, '#fafafa', 48)}
                  {block(140, id === 'tft' ? 90 : 68, 90, id === 'tft' ? 25 : 47, metal, 46)}
                </>
              )}
            </>
          )}
          <g fontFamily="monospace" fontSize="13" fill="#24384a">
            <text x="90" y="54">
              S
            </text>
            <text x="203" y="29">
              G
            </text>
            <text x="310" y="54">
              D
            </text>
          </g>
        </g>
      )}
    </svg>
  );
}
