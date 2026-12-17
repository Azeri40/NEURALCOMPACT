import { motion } from 'motion/react';
import { Download, FileCode2, FileJson, Database, Package } from 'lucide-react';
import { useState } from 'react';
import { Parallax, Reveal } from '../components/Motion';
import { WaferView } from '../three';

const artifacts = [
  { id: 'va', name: 'Verilog-A model', ext: '.va', icon: FileCode2, note: 'Circuit-ready compact model' },
  { id: 'cfg', name: 'Experiment config', ext: '.json', icon: FileJson, note: 'Template, constraints, seeds' },
  { id: 'data', name: 'Dataset manifest', ext: '.csv', icon: Database, note: 'Sources and sweep ranges' },
  { id: 'bundle', name: 'Reproducibility bundle', ext: '.zip', icon: Package, note: 'Everything needed to re-run' },
];

export default function Exports() {
  const [sel, setSel] = useState(artifacts[0].id);
  const a = artifacts.find((x) => x.id === sel)!;

  return (
    <>
      <section className="relative overflow-hidden">
        <div className="wrap grid gap-6 pt-14 md:pt-20 lg:grid-cols-12 lg:items-center">
          <div className="lg:col-span-5">
            <p className="eyebrow">Exports</p>
            <h1 className="display mt-5 text-[clamp(44px,6.5vw,96px)]">From silicon to SPICE.</h1>
            <p className="mt-6 max-w-sm text-lg leading-snug text-mute">Verilog-A models and reproducible experiment artifacts.</p>
          </div>
          <Parallax offset={50} className="h-[340px] sm:h-[460px] lg:col-span-7">
            <div className="relative h-full">
              <div className="absolute inset-[12%_10%] rounded-full bg-lime-soft/70 blur-0" />
              <div className="absolute inset-0">
                <WaferView />
              </div>
            </div>
          </Parallax>
        </div>
      </section>

      <section className="wrap mt-12 grid gap-4 lg:grid-cols-12">
        <Reveal className="lg:col-span-5">
          <ul className="divide-y divide-line overflow-hidden rounded-[28px] border border-line bg-white">
            {artifacts.map((x) => {
              const Icon = x.icon;
              const active = x.id === sel;
              return (
                <li key={x.id}>
                  <button onClick={() => setSel(x.id)} className={'flex w-full items-center gap-4 p-5 text-left transition-colors ' + (active ? 'bg-lime-soft/60' : 'hover:bg-canvas')}>
                    <span className={'grid h-11 w-11 shrink-0 place-items-center rounded-2xl transition-colors ' + (active ? 'bg-lime' : 'bg-canvas')}>
                      <Icon size={18} />
                    </span>
                    <span className="flex-1">
                      <span className="block font-semibold">{x.name}</span>
                      <span className="block text-sm text-mute">{x.note}</span>
                    </span>
                    <span className="font-mono text-xs text-mute">{x.ext}</span>
                  </button>
                </li>
              );
            })}
          </ul>
        </Reveal>

        <Reveal className="lg:col-span-7" delay={0.08}>
          <div className="flex h-full min-h-[360px] flex-col overflow-hidden rounded-[28px] border border-line bg-white">
            <div className="flex items-center justify-between border-b border-line px-5 py-3">
              <div className="flex items-center gap-2">
                <span className="h-2.5 w-2.5 rounded-full bg-silver" />
                <span className="h-2.5 w-2.5 rounded-full bg-silver" />
                <span className="h-2.5 w-2.5 rounded-full bg-silver" />
                <span className="ml-3 font-mono text-xs text-mute">artifact{a.ext}</span>
              </div>
              <button className="btn-ghost px-3.5 py-1.5 text-xs" disabled title="No artifact available">
                <Download size={13} /> Download
              </button>
            </div>
            <motion.div
              key={a.id}
              className="flex flex-1 flex-col items-center justify-center gap-3 p-10 text-center"
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.4 }}
            >
              <p className="text-xl font-semibold tracking-tight">No export artifacts</p>
              <p className="max-w-xs text-mute">Complete a successful model run to generate {a.name.toLowerCase()} files.</p>
            </motion.div>
          </div>
        </Reveal>
      </section>
    </>
  );
}
