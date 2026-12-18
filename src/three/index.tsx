import { lazy, Suspense, type ComponentType } from 'react';

// Every scene lives in one lazily loaded chunk so three.js never blocks first paint.
const load = () => import('./scenes');

function wrap<P extends object>(pick: (m: Awaited<ReturnType<typeof load>>) => ComponentType<P>) {
  const L = lazy(() => load().then((m) => ({ default: pick(m) })));
  return function Visual(props: P) {
    return (
      <Suspense fallback={<div className="h-full w-full animate-pulse rounded-[inherit] bg-black/[0.02]" />}>
        <L {...props} />
      </Suspense>
    );
  };
}

export const HeroChip = wrap((m) => m.HeroChip);
export const FinFETView = wrap((m) => m.FinFETView);
export const RRAMView = wrap((m) => m.RRAMView);
export const WaferView = wrap((m) => m.WaferView);
export const NeuralView = wrap((m) => m.NeuralView);
