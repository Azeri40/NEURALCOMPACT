import { Plus, Search } from 'lucide-react';
import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Reveal } from '../components/Motion';
import { NeuralView } from '../three';

const filters = ['All', 'FinFET', 'RRAM'] as const;
const columns = ['Run', 'Device', 'Status', 'Constraints', 'Created'];

export default function Experiments() {
  const navigate = useNavigate();
  const [filter, setFilter] = useState<(typeof filters)[number]>('All');
  const [query, setQuery] = useState('');

  return (
    <>
      <section className="wrap grid gap-8 pt-14 md:pt-20 lg:grid-cols-12 lg:items-end">
        <div className="lg:col-span-6">
          <p className="eyebrow">Experiments</p>
          <h1 className="display mt-5 text-[clamp(44px,6.5vw,96px)]">Every run, reproducible.</h1>
          <button className="btn-lime mt-8" onClick={() => navigate('/workspace')}>
            <Plus size={16} /> New experiment
          </button>
        </div>
        <div className="relative h-[300px] lg:col-span-6 lg:h-[380px]">
          <NeuralView />
        </div>
      </section>

      <section className="wrap mt-10">
        <Reveal>
          <div className="overflow-hidden rounded-[28px] border border-line bg-white">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line p-4">
              <div className="flex gap-1 rounded-full bg-canvas p-1">
                {filters.map((f) => (
                  <button
                    key={f}
                    onClick={() => setFilter(f)}
                    className={'rounded-full px-4 py-1.5 text-xs font-semibold transition-colors ' + (filter === f ? 'bg-ink text-white' : 'text-mute hover:text-ink')}
                  >
                    {f}
                  </button>
                ))}
              </div>
              <label className="flex w-full items-center gap-2 rounded-full border border-line px-4 py-2 text-sm sm:w-64">
                <Search size={14} className="text-mute" />
                <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search runs" className="w-full bg-transparent outline-none" aria-label="Search runs" />
              </label>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full min-w-[640px] text-left text-sm">
                <thead>
                  <tr className="border-b border-line">
                    {columns.map((c) => (
                      <th key={c} className="px-5 py-3 text-[11px] font-semibold tracking-[0.14em] text-mute uppercase">
                        {c}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td colSpan={columns.length} className="px-5 py-20 text-center">
                      <p className="text-xl font-semibold tracking-tight">No recorded runs</p>
                      <p className="mt-2 text-mute">Completed backend runs will appear here.</p>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </Reveal>
      </section>

      <section className="wrap mt-24">
        <Reveal>
          <p className="eyebrow">Run lifecycle</p>
        </Reveal>
        <div className="mt-6 grid gap-px overflow-hidden rounded-[28px] border border-line bg-line sm:grid-cols-2 lg:grid-cols-5">
          {['Draft', 'Queued', 'Training', 'Validated', 'Exported'].map((s, i) => (
            <Reveal key={s} delay={i * 0.06} className="bg-white">
              <div className="group h-full p-6 transition-colors duration-500 hover:bg-lime-soft">
                <span className="font-mono text-xs text-mute">0{i + 1}</span>
                <p className="mt-10 text-2xl font-semibold tracking-tight">{s}</p>
              </div>
            </Reveal>
          ))}
        </div>
      </section>
    </>
  );
}
