import { Reveal } from '../components/Motion';
import { ResultChart } from '../components/ResultChart';

const metrics = [
  { name: 'I–V / C–V fit error', unit: 'RMSE %' },
  { name: 'Vth / SS / DIBL / Ion/Ioff', unit: 'Δ vs reference' },
  { name: 'Physics constraints', unit: 'violations' },
  { name: 'SPICE convergence & runtime', unit: 'ms / sweep' },
];

export default function Benchmarks() {
  return (
    <>
      <section className="wrap pt-14 md:pt-20">
        <div className="grid gap-8 lg:grid-cols-12 lg:items-end">
          <div className="lg:col-span-7">
            <p className="eyebrow">Benchmarks</p>
            <h1 className="display mt-5 text-[clamp(44px,6.5vw,96px)]">
              Measured, <span className="bg-sun px-2">not claimed.</span>
            </h1>
          </div>
          <p className="max-w-sm text-lg leading-snug text-mute lg:col-span-4 lg:col-start-9 lg:pb-3">
            Accuracy, physical consistency and simulation performance — from logged runs only.
          </p>
        </div>
      </section>

      <section className="wrap mt-14">
        <div className="grid gap-px overflow-hidden rounded-[28px] border border-line bg-line sm:grid-cols-2 lg:grid-cols-4">
          {metrics.map((m, i) => (
            <Reveal key={m.name} delay={i * 0.06} className="bg-white p-6">
              <p className="text-sm font-semibold">{m.name}</p>
              <p className="mt-8 text-6xl font-semibold tracking-tight text-ink/25">—</p>
              <p className="mt-3 flex items-center justify-between text-xs text-mute">
                <span>Awaiting measured results</span>
                <span className="font-mono">{m.unit}</span>
              </p>
            </Reveal>
          ))}
        </div>
      </section>

      <section className="wrap mt-16 grid gap-4 lg:grid-cols-12">
        <Reveal className="lg:col-span-7">
          <div className="h-[380px] rounded-[28px] border border-line bg-white p-6">
            <ResultChart title="Transfer characteristic · model vs reference" xLabel="Vgs (V)" yLabel="Id (A)" data={[]} logY />
          </div>
        </Reveal>
        <Reveal className="lg:col-span-5" delay={0.08}>
          <div className="h-[380px] rounded-[28px] bg-lime-soft p-6">
            <ResultChart title="SPICE runtime per sweep" xLabel="Run" yLabel="ms" data={[]} />
          </div>
        </Reveal>
        <Reveal className="lg:col-span-5" delay={0.04}>
          <div className="h-[320px] rounded-[28px] bg-sun-pale p-6">
            <ResultChart title="RRAM switching · model vs data" xLabel="V (V)" yLabel="I (A)" data={[]} />
          </div>
        </Reveal>
        <Reveal className="lg:col-span-7" delay={0.1}>
          <div className="flex h-full min-h-[200px] flex-col justify-between rounded-[28px] border border-line bg-white p-8">
            <p className="eyebrow">Data policy</p>
            <p className="max-w-lg text-2xl font-semibold leading-tight tracking-tight">
              Charts display logged results from actual experiment runs. Nothing is simulated for display.
            </p>
          </div>
        </Reveal>
      </section>
    </>
  );
}
