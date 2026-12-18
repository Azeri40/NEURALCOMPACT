import { Link } from 'react-router-dom';
import { Gallery } from '../lab';
import { FinFETView, RRAMView } from '../three';
import { devices } from '../data';
import { useStudio } from '../state';

export default function Devices() {
  const { setDevice } = useStudio();
  return (
    <main className="wrap space-y-10 py-14">
      <p className="eyebrow">Device library / 07 notebooks</p>
      <h1 className="display text-[clamp(42px,6vw,84px)]">Device templates.</h1>
      <p className="max-w-2xl text-lg text-mute">
        Explore a device, inspect the benchmark code or train on a new sweep with Fizi. Each run keeps its own
        plots and Verilog-A files.
      </p>
      <Gallery />
      <h2 className="display pt-8 text-4xl">Pipeline specifications</h2>
      <div className="grid gap-5 md:grid-cols-2">
        {devices.map((d) => (
          <Link
            key={d.name}
            to="/workspace"
            onClick={() => setDevice(d.name)}
            className="rounded-3xl border border-line bg-white p-6"
          >
            <div className="relative h-64">{d.name === 'FinFET' ? <FinFETView /> : <RRAMView />}</div>
            <h3 className="text-2xl font-semibold">
              {d.name} · {d.desc}
            </h3>
            <p className="mt-2 text-mute">Synthetic pipeline preview · {d.constraints.join(' · ')}</p>
          </Link>
        ))}
      </div>
    </main>
  );
}
