import { createContext, useContext, useState, type ReactNode } from 'react';
import type { DeviceName } from './data';

interface Studio {
  draft: string;
  setDraft: (v: string) => void;
  device: DeviceName;
  setDevice: (d: DeviceName) => void;
}

const Ctx = createContext<Studio | null>(null);

export function StudioProvider({ children }: { children: ReactNode }) {
  const [draft, setDraft] = useState('');
  const [device, setDevice] = useState<DeviceName>('FinFET');
  return <Ctx.Provider value={{ draft, setDraft, device, setDevice }}>{children}</Ctx.Provider>;
}

export function useStudio() {
  const v = useContext(Ctx);
  if (!v) throw new Error('useStudio must be used inside StudioProvider');
  return v;
}
