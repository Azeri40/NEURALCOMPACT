import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';

export interface Point {
  x: number;
  y: number;
}

export interface Series {
  name: string;
  points: [number, number][];
}

/** Ink ramp for ordered families (e.g. one curve per Vds): dark = highest value. */
const RAMP = ['#b9bbb4', '#9a9c95', '#7b7d77', '#5c5e59', '#3f413d', '#2b2d2f', '#171717'];
const rampColor = (i: number, n: number) => (n <= 1 ? '#171717' : RAMP[Math.round((i / (n - 1)) * (RAMP.length - 1))]);

/** Lift the pen where the file's sweep jumps (e.g. 3 V back to 0 V) instead of drawing a line the data never traced. */
function withBreaks(points: [number, number][]): { x: number; y: number | null }[] {
  const steps = points.slice(1).map(([x], i) => Math.abs(x - points[i]![0])).filter((d) => d > 0).sort((a, b) => a - b);
  const typical = steps[Math.floor(steps.length / 2)] ?? 0;
  const out: { x: number; y: number | null }[] = [];
  points.forEach(([x, y], i) => {
    if (i > 0 && typical > 0 && Math.abs(x - points[i - 1]![0]) > 12 * typical) out.push({ x, y: null });
    out.push({ x, y });
  });
  return out;
}

const sci = (v: number) => {
  if (!Number.isFinite(v)) return '';
  const a = Math.abs(v);
  return a !== 0 && (a < 1e-2 || a >= 1e4) ? v.toExponential(1) : String(Number(v.toPrecision(3)));
};

/**
 * Plots logged run data or measured material data. With no data it renders the labelled axes frame
 * and an explicit "no data" message — it never synthesises curves.
 */
export function ResultChart({
  title,
  xLabel,
  yLabel,
  data = [],
  series,
  logY = false,
  scatter = false,
  emptyLabel = 'No logged data',
}: {
  title: string;
  xLabel: string;
  yLabel: string;
  data?: Point[];
  /** Several named curves; takes precedence over `data`. */
  series?: Series[];
  logY?: boolean;
  scatter?: boolean;
  emptyLabel?: string;
}) {
  const multi = series && series.length > 0 ? series : null;
  const has = multi ? multi.some((s) => s.points.length > 0) : data.length > 0;
  const many = multi !== null && multi.length > 1;
  return (
    <figure className="flex h-full flex-col">
      <figcaption className="flex items-baseline justify-between gap-4">
        <span className="text-sm font-semibold">{title}</span>
        <span className="font-mono text-[11px] text-mute">
          {yLabel} vs {xLabel}
        </span>
      </figcaption>
      <div className="relative mt-4 min-h-[220px] flex-1">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={has ? (multi ? undefined : data) : [{ x: 0 }, { x: 1 }]} margin={{ top: 8, right: 8, bottom: 18, left: 0 }}>
            <CartesianGrid stroke="#ecece6" vertical={false} />
            <XAxis
              dataKey="x"
              type="number"
              domain={['dataMin', 'dataMax']}
              allowDuplicatedCategory={false}
              tick={{ fontSize: 11, fill: '#6b6b6b' }}
              tickLine={false}
              axisLine={{ stroke: '#d9dbd6' }}
              label={{ value: xLabel, position: 'insideBottom', offset: -10, fontSize: 11, fill: '#6b6b6b' }}
              tickFormatter={has ? (multi ? sci : undefined) : () => ''}
            />
            <YAxis
              scale={logY && has ? 'log' : 'auto'}
              domain={['auto', 'auto']}
              allowDataOverflow={false}
              tick={{ fontSize: 11, fill: '#6b6b6b' }}
              tickLine={false}
              axisLine={false}
              width={multi ? 56 : 40}
              tickFormatter={has ? (multi ? sci : undefined) : () => ''}
            />
            {has && !multi && <Tooltip contentStyle={{ borderRadius: 12, border: '1px solid #e7e7e1', fontSize: 12 }} />}
            {has && multi && (
              <Tooltip
                contentStyle={{ borderRadius: 12, border: '1px solid #e7e7e1', fontSize: 12 }}
                formatter={(v: number) => sci(v)}
                labelFormatter={(v: number) => `${xLabel} ${sci(v)}`}
              />
            )}
            {has && !multi && <Line type="monotone" dataKey="y" stroke="#171717" strokeWidth={2} dot={false} animationDuration={1400} />}
            {has &&
              multi?.map((s, i) => (
                <Line
                  key={s.name + i}
                  name={s.name}
                  data={scatter ? s.points.map(([x, y]) => ({ x, y })) : withBreaks(s.points)}
                  dataKey="y"
                  type="linear"
                  stroke={scatter ? 'none' : rampColor(i, multi.length)}
                  strokeWidth={2}
                  dot={scatter ? { r: 1.6, fill: rampColor(i, multi.length), stroke: 'none' } : false}
                  isAnimationActive={false}
                />
              ))}
          </LineChart>
        </ResponsiveContainer>
        {!has && (
          <div className="pointer-events-none absolute inset-0 grid place-items-center pb-6">
            <span className="rounded-full border border-line bg-white px-3 py-1.5 text-xs font-medium text-mute">{emptyLabel}</span>
          </div>
        )}
      </div>
      {many && (
        <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-mute" aria-label="Legend">
          {multi.map((s, i) => (
            <li key={s.name + i} className="flex items-center gap-1.5">
              <span className="h-[2px] w-3.5 rounded-full" style={{ background: rampColor(i, multi.length) }} />
              {s.name}
            </li>
          ))}
        </ul>
      )}
    </figure>
  );
}
