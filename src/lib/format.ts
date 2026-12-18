/** Number and date formatting for scientific values. Never invents a value: null stays "—". */

const SI: [number, string][] = [
  [1e-15, 'f'],
  [1e-12, 'p'],
  [1e-9, 'n'],
  [1e-6, 'µ'],
  [1e-3, 'm'],
  [1, ''],
  [1e3, 'k'],
  [1e6, 'M'],
  [1e9, 'G'],
];

export const DASH = '—';

/** Formats with an SI prefix for physical units (A, V, F, s, Ω…), plain otherwise. */
export function fmtValue(value: number | null | undefined, unit?: string | null, digits = 3): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return DASH;
  const u = unit ?? '';
  const physical = /^(A|V|F|s|Ω|ohm|S|W|Hz|A\/V|V\/dec|mV\/V)$/.test(u);
  if (physical && value !== 0 && u !== 'V/dec' && u !== 'mV/V') {
    const abs = Math.abs(value);
    let pick = SI[0]!;
    for (const p of SI) if (abs >= p[0] * 0.9995) pick = p;
    const scaled = value / pick[0];
    return `${trim(scaled, digits)} ${pick[1]}${u}`;
  }
  if (u === 'fraction') return `${trim(value * 100, digits)} %`;
  return `${fmtNumber(value, digits)}${u ? ` ${u}` : ''}`;
}

export function fmtNumber(value: number | null | undefined, digits = 3): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return DASH;
  const abs = Math.abs(value);
  if (abs !== 0 && (abs < 1e-3 || abs >= 1e6)) return value.toExponential(Math.max(0, digits - 1)).replace('e', 'e');
  return trim(value, digits);
}

function trim(v: number, digits: number) {
  const s = Number(v.toPrecision(digits));
  return Math.abs(s) >= 1000 ? s.toLocaleString('en-US', { maximumFractionDigits: 0 }) : String(s);
}

export function fmtDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds)) return DASH;
  const s = Math.round(seconds);
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m ${s % 60}s`;
  const h = Math.floor(m / 60);
  if (h < 48) return `${h}h ${m % 60}m`;
  return `${Math.floor(h / 24)}d ${h % 24}h`;
}

export function fmtDate(iso: string | null | undefined, withTime = true): string {
  if (!iso) return DASH;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return DASH;
  return d.toLocaleString('en-GB', {
    day: '2-digit',
    month: 'short',
    year: withTime ? undefined : 'numeric',
    ...(withTime && { hour: '2-digit', minute: '2-digit' }),
  });
}

export function fmtRelative(iso: string | null | undefined): string {
  if (!iso) return DASH;
  const t = new Date(iso).getTime();
  if (Number.isNaN(t)) return DASH;
  const diff = (Date.now() - t) / 1000;
  if (Math.abs(diff) < 60) return 'just now';
  const units: [number, string][] = [
    [60, 'min'],
    [3600, 'h'],
    [86400, 'd'],
  ];
  let out = `${Math.round(diff / 60)} min`;
  for (const [sec, label] of units) if (Math.abs(diff) >= sec) out = `${Math.round(diff / sec)} ${label}`;
  return `${out} ago`;
}

export function fmtBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 ** 2) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 ** 2).toFixed(1)} MB`;
}

/** "_fixture-finfet_n-pcnn_hard-20261201-120000-aaaaaaa" -> "pcnn_hard · 01 Dec" style short label. */
export function shortRun(runId: string): string {
  const m = /^_?(?:fixture-)?([a-z0-9_]+)-([a-z0-9_]+)-(\d{8})-(\d{6})-([0-9a-f]{7})$/.exec(runId);
  if (!m) return runId.length > 28 ? `${runId.slice(0, 26)}…` : runId;
  return `${m[2]} · ${m[5]}`;
}

export const isFixtureRun = (runId: string) => runId.startsWith('_');
