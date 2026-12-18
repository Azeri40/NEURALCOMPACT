import { FileText } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { materialsApi, type MaterialDataset, type MaterialPlot, type SeriesResponse } from '../api/materials';
import { ResultChart } from './ResultChart';

const unitOf = (ds: MaterialDataset, col: string) => {
  const u = ds.units?.[col];
  return u ? ` (${u})` : '';
};

function axisLabels(ds: MaterialDataset, p: MaterialPlot): [string, string] {
  if (p.transform === 'ecdf') return [`${p.x}${unitOf(ds, p.x as string)}`, 'Cumulative fraction'];
  if (p.transform === 'magnitude') return ['|in|', '|out|'];
  const y = p.y as string;
  return [`${p.x}${unitOf(ds, p.x as string)}`, `${p.log_y ? `|${y}|` : y}${unitOf(ds, y)}`];
}

/** Measured / simulated curves from the lab's materials, exactly as stored in the source file (downsampled). */
export function MaterialsData({ datasets }: { datasets: MaterialDataset[] }) {
  const plottable = useMemo(() => datasets.filter((d) => d.plots.length > 0), [datasets]);
  const [di, setDi] = useState(0);
  const ds = plottable[Math.min(di, plottable.length - 1)];
  const [plotId, setPlotId] = useState<string>('');
  const [group, setGroup] = useState<string>('');
  const [data, setData] = useState<SeriesResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!ds) return;
    setPlotId(ds.plots[0]!.id);
    setGroup(ds.groups?.[0] ?? 'all');
  }, [ds]);

  useEffect(() => {
    if (!ds || !plotId || !group) return;
    let alive = true;
    setError(null);
    materialsApi
      .series(ds.id, plotId, group)
      .then((r) => alive && setData(r))
      .catch((e) => alive && (setData(null), setError(e instanceof Error ? e.message : 'Unavailable')));
    return () => {
      alive = false;
    };
  }, [ds, plotId, group]);

  if (!ds) return null;
  const plot = ds.plots.find((p) => p.id === plotId) ?? ds.plots[0]!;
  const [xl, yl] = axisLabels(ds, plot);
  const current = data && data.dataset === ds.id && data.plot === plot.id ? data.series : [];

  return (
    <div className="flex h-full flex-col">
      <div className="flex flex-wrap items-center gap-2">
        {plottable.length > 1 && (
          <div className="flex gap-1 rounded-full bg-canvas p-1">
            {plottable.map((d, i) => (
              <button
                key={d.id}
                onClick={() => setDi(i)}
                className={'rounded-full px-3.5 py-1.5 text-xs font-semibold transition-colors ' + (d.id === ds.id ? 'bg-ink text-white' : 'text-mute hover:text-ink')}
                title={d.file}
              >
                {d.title.replace(/^.*?,\s*/, '')}
              </button>
            ))}
          </div>
        )}
        {ds.plots.length > 1 && (
          <div className="flex gap-1 rounded-full bg-canvas p-1">
            {ds.plots.map((p) => (
              <button
                key={p.id}
                onClick={() => setPlotId(p.id)}
                className={'rounded-full px-3.5 py-1.5 text-xs font-semibold transition-colors ' + (p.id === plot.id ? 'bg-ink text-white' : 'text-mute hover:text-ink')}
              >
                {p.title}
              </button>
            ))}
          </div>
        )}
        {ds.groups && ds.groups.length > 1 && (
          <label className="flex items-center gap-2 rounded-full border border-line bg-white px-3.5 py-1.5 text-xs">
            <span className="text-mute">{ds.group_by?.join(', ')}</span>
            <select value={group} onChange={(e) => setGroup(e.target.value)} className="bg-transparent font-mono font-semibold outline-none" aria-label="Device">
              {ds.groups.map((g) => (
                <option key={g} value={g}>
                  {g}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>
      <div className="mt-5 h-[340px]">
        <ResultChart
          title={ds.plots.length > 1 ? plot.title : ds.title}
          xLabel={xl}
          yLabel={yl}
          series={current}
          logY={!!plot.log_y}
          scatter={!!plot.scatter}
          emptyLabel={error ? 'Data unavailable' : 'Loading'}
        />
      </div>
      <p className="mt-3 flex items-center gap-1.5 font-mono text-[11px] text-mute">
        <FileText size={12} /> materials/{ds.file}
        {current.length > 0 && <span>· {current.reduce((n, s) => n + s.n, 0)} rows</span>}
      </p>
    </div>
  );
}
