import { ArrowUpRight } from 'lucide-react';
import { Fragment, useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { materialsApi, type MaterialDevice } from '../api/materials';
import { MaterialsData } from '../components/MaterialsData';
import { devices } from '../data';
import { useStudio } from '../state';
import { ImageReveal, PageIntro, Reveal } from '../components/Motion';
import { FinFETView, RRAMView } from '../three';

export default function Devices() {
  const { setDevice } = useStudio();
  const navigate = useNavigate();
  const [lib, setLib] = useState<MaterialDevice[] | null>(null);
  useEffect(() => {
    materialsApi
      .devices()
      .then((r) => setLib(r.devices))
      .catch(() => setLib(null));
  }, []);
  const materialsOf = (name: string) => lib?.find((m) => m.name.toLowerCase() === name.toLowerCase());
  const extra = (lib ?? []).filter((m) => m.files.length > 0 && !devices.some((d) => d.name.toLowerCase() === m.name.toLowerCase()));
  const total = devices.length + extra.length;

  return (
    <>
      <PageIntro index="Device Library" title={<>Open device<br />templates.</>} lead="Editable specifications — data, physics and export, per device." />

      <div className="wrap space-y-28">
        {devices.map((d, i) => {
          const flip = i % 2 === 1;
          const mat = materialsOf(d.name);
          return (
            <Fragment key={d.name}>
            <section className="grid items-center gap-10 lg:grid-cols-12 lg:gap-16">
              <ImageReveal className={'rounded-[36px] lg:col-span-7 ' + (flip ? 'lg:order-2' : '')}>
                <div className={'relative h-[420px] sm:h-[540px] ' + (flip ? 'bg-sun-pale' : 'bg-lime-soft/60')}>
                  {d.name === 'FinFET' ? <FinFETView interactive /> : <RRAMView interactive />}
                  <span className="absolute top-6 right-6 font-mono text-xs text-ink/50">0{i + 1} / 0{total}</span>
                </div>
              </ImageReveal>

              <div className={'lg:col-span-5 ' + (flip ? 'lg:order-1' : '')}>
                <Reveal>
                  <p className="eyebrow">{d.kind}</p>
                  <h2 className="display mt-4 text-[clamp(56px,7vw,96px)]">{d.name}</h2>
                  <p className="mt-3 text-lg text-mute">{d.desc}</p>
                </Reveal>

                <Reveal delay={0.1}>
                  <dl className="mt-10 divide-y divide-line border-y border-line text-sm">
                    <div className="grid grid-cols-3 gap-4 py-4">
                      <dt className="text-mute">Data source</dt>
                      <dd className="col-span-2 font-semibold">{d.source}</dd>
                    </div>
                    {lib && (
                      <div className="grid grid-cols-3 gap-4 py-4">
                        <dt className="text-mute">Materials</dt>
                        <dd className="col-span-2 space-y-1 font-mono text-xs">
                          {mat && mat.files.length > 0 ? mat.files.map((f) => <p key={f.path}>{f.path}</p>) : <p className="text-mute">None in materials folder</p>}
                        </dd>
                      </div>
                    )}
                    <div className="grid grid-cols-3 gap-4 py-4">
                      <dt className="text-mute">Constraints</dt>
                      <dd className="col-span-2 space-y-1 font-semibold">
                        {d.constraints.map((c) => (
                          <p key={c}>{c}</p>
                        ))}
                      </dd>
                    </div>
                    <div className="grid grid-cols-3 gap-4 py-4">
                      <dt className="text-mute">Signals</dt>
                      <dd className="col-span-2 font-mono text-xs">
                        {d.inputs.join(', ')} <span className="text-mute">→</span> {d.outputs.join(', ')}
                      </dd>
                    </div>
                    <div className="grid grid-cols-3 gap-4 py-4">
                      <dt className="text-mute">Exporter</dt>
                      <dd className="col-span-2 font-semibold">Verilog-A</dd>
                    </div>
                  </dl>
                  <button
                    className="btn-ink mt-8"
                    onClick={() => {
                      setDevice(d.name);
                      navigate('/workspace');
                    }}
                  >
                    Configure {d.name} <ArrowUpRight size={16} />
                  </button>
                  {mat && (
                    <Link to={`/devices/${mat.id}`} className="btn-ghost mt-8 ml-3">
                      Materials <ArrowUpRight size={16} />
                    </Link>
                  )}
                </Reveal>
              </div>
            </section>
            {mat && mat.datasets.some((x) => x.plots.length > 0) && (
              <Reveal>
                <div className="rounded-[28px] border border-line bg-white p-6 sm:p-8">
                  <p className="eyebrow mb-5">{d.name} · Measured data</p>
                  <MaterialsData datasets={mat.datasets} />
                </div>
              </Reveal>
            )}
            </Fragment>
          );
        })}

        {extra.map((m, j) => {
          const i = devices.length + j;
          const flip = i % 2 === 1;
          const notebooks = m.files.filter((f) => f.kind === 'notebook');
          const csv = m.datasets.find((x) => x.units);
          return (
            <section key={m.id} className="grid items-center gap-10 lg:grid-cols-12 lg:gap-16">
              <ImageReveal className={'rounded-[36px] lg:col-span-7 ' + (flip ? 'lg:order-2' : '')}>
                <div className={'relative min-h-[420px] p-6 sm:min-h-[540px] sm:p-8 ' + (flip ? 'bg-sun-pale' : 'bg-lime-soft/60')}>
                  <div className="h-full rounded-[24px] bg-white p-5 sm:p-6">
                    {m.datasets.some((x) => x.plots.length > 0) ? (
                      <MaterialsData datasets={m.datasets} />
                    ) : (
                      <p className="text-sm text-mute">No plottable dataset</p>
                    )}
                  </div>
                  <span className="absolute top-3 right-6 font-mono text-xs text-ink/50">
                    {String(i + 1).padStart(2, '0')} / {String(total).padStart(2, '0')}
                  </span>
                </div>
              </ImageReveal>

              <div className={'lg:col-span-5 ' + (flip ? 'lg:order-1' : '')}>
                <Reveal>
                  <p className="eyebrow">{m.kind}</p>
                  <h2 className="display mt-4 text-[clamp(56px,7vw,96px)]">{m.name}</h2>
                  {m.datasets[0] && <p className="mt-3 text-lg text-mute">{m.datasets[0].title}</p>}
                </Reveal>
                <Reveal delay={0.1}>
                  <dl className="mt-10 divide-y divide-line border-y border-line text-sm">
                    <div className="grid grid-cols-3 gap-4 py-4">
                      <dt className="text-mute">Materials</dt>
                      <dd className="col-span-2 space-y-1 font-mono text-xs">
                        {m.files.map((f) => (
                          <p key={f.path}>{f.path}</p>
                        ))}
                      </dd>
                    </div>
                    {csv?.units && (
                      <div className="grid grid-cols-3 gap-4 py-4">
                        <dt className="text-mute">Columns</dt>
                        <dd className="col-span-2 font-mono text-xs">{Object.keys(csv.units).join(', ')}</dd>
                      </div>
                    )}
                    {notebooks.length > 0 && (
                      <div className="grid grid-cols-3 gap-4 py-4">
                        <dt className="text-mute">Model</dt>
                        <dd className="col-span-2 space-y-1 font-semibold">
                          {notebooks.map((n) => (
                            <p key={n.path}>{n.title}</p>
                          ))}
                        </dd>
                      </div>
                    )}
                    <div className="grid grid-cols-3 gap-4 py-4">
                      <dt className="text-mute">Verilog-A</dt>
                      <dd className="col-span-2">
                        {m.verilog_a.length > 0 ? (
                          <>
                            <p className="font-mono text-xs">{m.verilog_a.map((v) => v.module).join(', ')}</p>
                            <p className="mt-1 text-xs text-mute">Reported by the notebook output; .va files are not in materials</p>
                          </>
                        ) : (
                          <p className="text-mute">Not available</p>
                        )}
                      </dd>
                    </div>
                  </dl>
                  <Link to={`/devices/${m.id}`} className="btn-ink mt-8">
                    Open {m.name} <ArrowUpRight size={16} />
                  </Link>
                </Reveal>
              </div>
            </section>
          );
        })}
      </div>

      <p className="wrap mt-20 text-sm text-mute">Template specifications only; implementation pending backend integration.</p>
    </>
  );
}
