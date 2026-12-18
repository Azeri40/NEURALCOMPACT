import { motion } from 'motion/react';
import { Check, CircleDashed, Play, Plug, RotateCcw } from 'lucide-react';
import { useEffect, useState } from 'react';
import { devices, pipeline, type DeviceName } from '../data';
import { useStudio } from '../state';
import { ResultChart } from '../components/ResultChart';
import { FinFETView, RRAMView } from '../three';

function Panel({ title, children, className = '' }: { title: string; children: React.ReactNode; className?: string }) {
  return (
    <section className={'border-line p-5 ' + className}>
      <h2 className="eyebrow mb-4">{title}</h2>
      {children}
    </section>
  );
}

export default function Workspace() {
  const { draft, setDraft, device, setDevice } = useStudio();
  const spec = devices.find((d) => d.name === device)!;
  const [enabled, setEnabled] = useState<Record<string, boolean>>({});
  useEffect(() => setEnabled(Object.fromEntries(spec.constraints.map((c) => [c, true]))), [spec]);

  return (
    <div className="wrap pt-8 md:pt-12">
      <div className="flex flex-wrap items-end justify-between gap-6">
        <div>
          <p className="eyebrow">AI Workspace</p>
          <h1 className="mt-3 text-4xl font-semibold tracking-[-0.04em] md:text-5xl">Configure an experiment.</h1>
        </div>
        <div className="flex items-center gap-2 rounded-full border border-line bg-white px-3.5 py-2 text-xs font-semibold">
          <span className="relative flex h-2 w-2">
            <span className="absolute inset-0 rounded-full bg-mute/40" />
          </span>
          Pipeline preview
        </div>
      </div>

      <motion.div
        className="mt-8 overflow-hidden rounded-[28px] border border-line bg-white"
        initial={{ opacity: 0, y: 24 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.8, ease: [0.22, 1, 0.36, 1] }}
      >
        {/* toolbar */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line bg-canvas/60 px-5 py-3">
          <div className="flex items-center gap-2 font-mono text-xs text-mute">
            <span>experiments</span>/<span className="text-ink">untitled-{device.toLowerCase()}</span>
          </div>
          <div className="flex items-center gap-2">
            <button className="btn-ghost px-3.5 py-2 text-xs" onClick={() => setDraft('')} disabled={!draft}>
              <RotateCcw size={14} /> Clear
            </button>
            <button className="btn-ink px-4 py-2 text-xs" onClick={() => window.location.assign("/devices")}>
              <Play size={14} /> Open notebooks
            </button>
          </div>
        </div>

        <div className="grid lg:grid-cols-[280px_minmax(0,1fr)_340px]">
          {/* left — configuration */}
          <aside className="border-b border-line lg:border-r lg:border-b-0">
            <Panel title="Device template" className="border-b">
              <div className="grid grid-cols-2 gap-1 rounded-2xl bg-canvas p-1">
                {devices.map((d) => (
                  <button
                    key={d.name}
                    onClick={() => setDevice(d.name as DeviceName)}
                    className="relative rounded-xl py-2.5 text-sm font-semibold"
                    aria-pressed={device === d.name}
                  >
                    {device === d.name && <motion.span layoutId="device-seg" className="absolute inset-0 rounded-xl bg-white shadow-sm ring-1 ring-line" />}
                    <span className="relative">{d.name}</span>
                  </button>
                ))}
              </div>
              <dl className="mt-4 space-y-2 text-sm">
                <div className="flex justify-between gap-4">
                  <dt className="text-mute">Type</dt>
                  <dd className="font-semibold">{spec.desc}</dd>
                </div>
                <div className="flex justify-between gap-4">
                  <dt className="text-mute">Data</dt>
                  <dd className="text-right font-semibold">{spec.source}</dd>
                </div>
              </dl>
            </Panel>

            <Panel title="Physics constraints" className="border-b">
              <ul className="space-y-1">
                {spec.constraints.map((c) => (
                  <li key={c}>
                    <label className="flex cursor-pointer items-center gap-3 rounded-xl px-2 py-2 text-sm hover:bg-canvas">
                      <input
                        type="checkbox"
                        className="peer sr-only"
                        checked={!!enabled[c]}
                        onChange={(e) => setEnabled((s) => ({ ...s, [c]: e.target.checked }))}
                      />
                      <span className="grid h-5 w-5 place-items-center rounded-md border border-line bg-white text-ink transition-colors peer-checked:border-lime peer-checked:bg-lime peer-focus-visible:ring-2 peer-focus-visible:ring-ink">
                        {enabled[c] && <Check size={13} strokeWidth={3} />}
                      </span>
                      {c}
                    </label>
                  </li>
                ))}
              </ul>
            </Panel>

            <Panel title="Signals">
              <div className="space-y-3 text-sm">
                {(['inputs', 'outputs'] as const).map((k) => (
                  <div key={k}>
                    <p className="mb-1.5 text-xs text-mute capitalize">{k}</p>
                    <div className="flex flex-wrap gap-1.5">
                      {spec[k].map((s) => (
                        <span key={s} className={'rounded-lg px-2 py-1 font-mono text-xs ' + (k === 'inputs' ? 'bg-canvas' : 'bg-lime-soft')}>
                          {s}
                        </span>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            </Panel>
          </aside>

          {/* center — question, plan, monitor */}
          <div className="min-w-0 border-b border-line lg:border-b-0">
            <Panel title="Research question" className="border-b">
              <textarea
                rows={5}
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                placeholder="Describe your experiment…"
                className="w-full resize-y rounded-2xl border border-line bg-canvas/50 p-4 text-[15px] leading-relaxed outline-none transition-colors focus:border-ink/30 focus:bg-white"
              />
              <div className="mt-3 flex items-start gap-3 rounded-2xl bg-sun-pale px-4 py-3 text-sm">
                <Plug size={16} className="mt-0.5 shrink-0" />
                <span>This is a specification preview. Open the notebook library to train with Fizi. FinFET has no notebook in this branch.</span>
              </div>
            </Panel>

            <Panel title="Execution plan" className="border-b">
              <ol className="grid gap-2 sm:grid-cols-4">
                {pipeline.map((p, i) => (
                  <li key={p.step} className="rounded-2xl border border-line p-3.5">
                    <div className="flex items-center justify-between">
                      <span className="font-mono text-[11px] text-mute">0{i + 1}</span>
                      <CircleDashed size={14} className="text-mute" />
                    </div>
                    <p className="mt-3 text-sm font-semibold">{p.step}</p>
                    <p className="mt-0.5 text-xs leading-snug text-mute">{p.detail}</p>
                  </li>
                ))}
              </ol>
            </Panel>

            <Panel title="Training monitor">
              <div className="h-[260px]">
                <ResultChart title="Loss" xLabel="Epoch" yLabel="Loss" data={[]} logY />
              </div>
            </Panel>
          </div>

          {/* right — device inspector */}
          <aside className="lg:border-l lg:border-line">
            <Panel title="Device inspector" className="border-b">
              <div className="relative h-[300px] overflow-hidden rounded-2xl bg-canvas">
                <div className="dot-grid absolute inset-0 opacity-50" />
                {device === 'FinFET' ? <FinFETView key="f" interactive /> : <RRAMView key="r" interactive />}
              </div>
            </Panel>
            <Panel title="Export target">
              <div className="flex items-center justify-between rounded-2xl border border-line p-4">
                <div>
                  <p className="font-mono text-sm font-semibold">{device.toLowerCase()}_nn.va</p>
                  <p className="mt-0.5 text-xs text-mute">Verilog-A · not generated</p>
                </div>
                <span className="h-2.5 w-2.5 rounded-full bg-line" />
              </div>
            </Panel>
          </aside>
        </div>
      </motion.div>
    </div>
  );
}
