import { Link, useSearchParams } from 'react-router-dom';
import { Results, label, templates, uploaded, useLab } from '../lab';
export default function Experiments() {
  const { lab, error } = useLab();
  const [params, set] = useSearchParams();
  const runs = lab?.runs ?? [];
  const selected = runs.find((r) => r.id === params.get('run')) ?? (!params.get('run') ? runs[0] : undefined);
  const base = runs.find((r) => r.device === selected?.device && !uploaded(r) && r.status === 'complete');
  return (
    <main className="wrap py-14">
      <p className="eyebrow">Benchmarks & exports / {runs.length} runs</p>
      <div className="my-8 flex flex-wrap items-center justify-between gap-5">
        <h1 className="display text-[clamp(44px,6vw,82px)]">Experiments</h1>
        <Link to="/devices" className="btn-lime">
          Open templates ↗
        </Link>
      </div>
      {error ? (
        'Cannot connect to the local lab.'
      ) : !lab ? (
        'Loading…'
      ) : !runs.length ? (
        'No matching runs yet.'
      ) : (
        <div className="grid items-start gap-6 lg:grid-cols-[300px_1fr]">
          <div className="max-h-72 overflow-auto rounded-3xl border border-line bg-white lg:max-h-[75vh]">
            {runs.map((r) => (
              <button
                key={r.id}
                onClick={() => set({ run: r.id })}
                className={
                  'block w-full border-b border-line p-5 text-left hover:bg-lime-soft ' +
                  (r.id === selected?.id ? 'bg-lime-soft' : '')
                }
              >
                <strong>{templates[r.device][0]}</strong>
                <span className="float-right text-xs">{r.status}</span>
                <p className="mt-2 text-xs">{label(r)}</p>
              </button>
            ))}
          </div>
          {selected ? (
            <div className="min-w-0 space-y-4">
              <Link to={'/devices/' + selected.device} className="text-sm font-semibold underline">
                View {templates[selected.device][0]} template
              </Link>
              <Results key={selected.id} run={selected} base={base} />
            </div>
          ) : (
            <p>Run unavailable. Select another experiment.</p>
          )}
        </div>
      )}
    </main>
  );
}
