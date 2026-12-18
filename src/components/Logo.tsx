import { asset } from '../data';
/**
 * CompactAI mark: a die seen from above. A single lime trace bends into a "C"
 * and terminates in a node — circuit and neuron in one stroke.
 */
export function LogoMark({ size = 32 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 40 40" aria-hidden="true">
      <rect x="4" y="4" width="32" height="32" rx="9" fill="#171717" />
      {[12, 20, 28].map((p) => (
        <g key={p} stroke="#171717" strokeWidth="2" strokeLinecap="round">
          <line x1={p} y1="0.8" x2={p} y2="3" />
          <line x1={p} y1="37" x2={p} y2="39.2" />
          <line x1="0.8" y1={p} x2="3" y2={p} />
          <line x1="37" y1={p} x2="39.2" y2={p} />
        </g>
      ))}
      <path d="M26.5 13.2A9 9 0 1 0 26.5 26.8" fill="none" stroke="#D5EB55" strokeWidth="3.2" strokeLinecap="round" />
      <circle cx="26.6" cy="20" r="2.6" fill="#F5DC65" />
    </svg>
  );
}

export function Logo() {
  return (
    <span className="flex items-center gap-2.5">
      <LogoMark />
      <span className="text-[19px] font-bold tracking-[-0.04em]">
        Compact<span className="relative">AI<span className="absolute -bottom-0.5 left-0 h-[3px] w-full rounded-full bg-lime" /></span>
      </span>
    </span>
  );
}

export function AIAcademyBadge({ compact = false }: { compact?: boolean }) {
  return (
    <span className="group flex items-center gap-2.5" aria-label="AI Academy">
      <img src={asset('/aiacademy-logo.jpg')} alt="AI Academy logo" className="h-9 w-9 rounded-[10px] object-cover transition-transform duration-500 group-hover:rotate-[-6deg]" />
      {!compact && (
        <span className="leading-tight">
          <span className="block text-[10px] font-semibold uppercase tracking-[0.16em] text-mute">Built at</span>
          <span className="block text-sm font-bold tracking-tight">AI Academy</span>
        </span>
      )}
    </span>
  );
}
