import { motion } from 'motion/react';
import { asset, project, team } from '../data';
import { Reveal } from '../components/Motion';

const tones = ['bg-lime', 'bg-sun-pale', 'bg-silver/60', 'bg-sun', 'bg-lime-soft'];

function initials(name: string) {
  return name
    .split(' ')
    .map((p) => p[0])
    .join('');
}

export default function Team() {
  return (
    <>
      <section className="wrap pt-14 md:pt-20">
        <p className="eyebrow">{project.team}</p>
        <motion.h1
          className="display mt-5 max-w-5xl text-[clamp(40px,5.6vw,84px)]"
          initial={{ opacity: 0, y: 30 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.9, ease: [0.22, 1, 0.36, 1] }}
        >
          Five people. One compact model.
        </motion.h1>
        <p className="mt-6 max-w-2xl text-lg leading-snug text-mute">{project.title}</p>
      </section>

      <section className="wrap mt-16 grid grid-cols-2 gap-x-4 gap-y-10 md:grid-cols-3 lg:grid-cols-5">
        {team.map((m, i) => (
          <Reveal key={m.name} delay={i * 0.07} className={i % 2 === 1 ? 'lg:mt-16' : ''}>
            <figure className="group">
              <div className={'relative aspect-[4/5] overflow-hidden rounded-[24px] ' + tones[i % tones.length]}>
                {m.photo ? (
                  <img src={asset(m.photo)} alt={m.name} className="h-full w-full object-cover grayscale transition-all duration-700 group-hover:scale-[1.04] group-hover:grayscale-0" />
                ) : (
                  <div className="absolute inset-0 grid place-items-center">
                    <span className="text-[clamp(40px,5vw,72px)] font-semibold tracking-[-0.06em] text-ink/80 transition-transform duration-700 group-hover:scale-110">
                      {initials(m.name)}
                    </span>
                  </div>
                )}
                <span className="absolute top-4 left-4 font-mono text-[11px] text-ink/50">0{i + 1}</span>
              </div>
              <figcaption className="mt-4 text-lg font-semibold tracking-tight">{m.name}</figcaption>
            </figure>
          </Reveal>
        ))}
      </section>

      <section className="wrap mt-28">
        <Reveal>
          <div className="grid items-center gap-8 overflow-hidden rounded-[36px] bg-[#1b1c33] p-8 text-white sm:p-12 md:grid-cols-12">
            <img src={asset('/aiacademy-logo.jpg')} alt="AI Academy logo" className="h-28 w-28 rounded-3xl md:col-span-2" />
            <div className="md:col-span-7">
              <p className="eyebrow text-white/50">Developed at</p>
              <p className="mt-3 text-4xl font-semibold tracking-tight md:text-5xl">AI Academy</p>
            </div>
            <p className="text-sm leading-relaxed text-white/60 md:col-span-3">{project.team} · Research project 2026</p>
          </div>
        </Reveal>
      </section>
    </>
  );
}
