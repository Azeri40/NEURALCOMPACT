/** URL of a file in /public that also works when the site is served from a sub-path (GitHub Pages). */
export const asset = (path: string) => import.meta.env.BASE_URL + path.replace(/^\//, '');

export const nav = [
  { label: 'Home', path: '/' },
  { label: 'AI Workspace', path: '/workspace' },
  { label: 'Fizi AI', path: '/fizi' },
  { label: 'Device Library', path: '/devices' },
  { label: 'Experiments', path: '/experiments' },
  { label: 'Benchmarks', path: '/benchmarks' },
  { label: 'Lab', path: '/lab' },
  { label: 'Exports', path: '/exports' },
  { label: 'Team', path: '/team' },
] as const;

export type DeviceName = 'FinFET' | 'RRAM';

export interface Device {
  name: DeviceName;
  desc: string;
  source: string;
  kind: string;
  /** Physical constraints the template is designed to enforce (specification, not results). */
  constraints: string[];
  inputs: string[];
  outputs: string[];
}

export const devices: Device[] = [
  {
    name: 'FinFET',
    desc: 'Field-effect transistor',
    kind: 'Logic transistor',
    source: 'ngspice / BSIM-CMG',
    constraints: ['Zero current at Vds = 0', 'Monotonic in Vgs', 'Charge conservation'],
    inputs: ['Vgs', 'Vds', 'Geometry'],
    outputs: ['Id', 'Cgg', 'Vth'],
  },
  {
    name: 'RRAM',
    desc: 'Resistive random-access memory',
    kind: 'Non-volatile memory',
    source: 'Published datasets',
    constraints: ['Bounded conductance', 'Set / reset hysteresis', 'State continuity'],
    inputs: ['V', 'State', 'Pulse'],
    outputs: ['I', 'G', 'Retention'],
  },
];

export interface Member {
  name: string;
  /** Path under /public, e.g. '/team/tural-usubov.jpg'. Leave empty until photos are added. */
  photo: string;
}

export const project = {
  team: 'Team 17',
  title: 'Agentic Neural Compact Modeling Platform with Physics-Constrained Device Templates',
};

export const team: Member[] = [
  { name: 'Tural Usubov', photo: '' },
  { name: 'Ruslan Sadigov', photo: '' },
  { name: 'Samur Eyyubov', photo: '' },
  { name: 'Polad Ibrahimli', photo: '' },
  { name: 'Ali Huseynli', photo: '' },
];

export const pipeline = [
  { step: 'Data', detail: 'Simulated or measured device curves' },
  { step: 'Physics', detail: 'Constraint set from the template' },
  { step: 'Training', detail: 'Neural compact model fit' },
  { step: 'Verilog-A', detail: 'Circuit-ready model export' },
];
