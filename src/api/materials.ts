import { api, apiBase, authHeaders } from './client';

/** Lab materials (materials/ folder) as indexed by backend/knowledge: values come from the files. */
export interface MaterialPlot {
  id: string;
  title: string;
  x: string | string[];
  y?: string | string[];
  log_y?: boolean;
  scatter?: boolean;
  transform?: 'ecdf' | 'magnitude';
  series_by?: string;
}

export interface MaterialDataset {
  id: string;
  file: string;
  title: string;
  rows?: number;
  group_by?: string[];
  groups?: string[];
  plots: MaterialPlot[];
  units?: Record<string, string | null>;
  notes?: string | null;
  arrays?: Record<string, { shape: number[]; dtype: string; value?: number }>;
}

export interface MaterialFile {
  path: string;
  kind: string;
  title: string;
  status: string;
  detail: string | null;
}

export interface MaterialDevice {
  id: string;
  name: string;
  kind: string;
  files: MaterialFile[];
  datasets: MaterialDataset[];
  verilog_a: { module: string; reported_path: string; source: string }[];
}

export interface SeriesResponse {
  dataset: string;
  plot: string;
  group: string;
  series: { name: string; n: number; points: [number, number][] }[];
}

export const materialsApi = {
  devices: () => api<{ available: boolean; devices: MaterialDevice[] }>('/api/materials/devices'),
  series: (dataset: string, plot: string, group: string) =>
    api<SeriesResponse>(`/api/materials/datasets/${encodeURIComponent(dataset)}/series?plot=${encodeURIComponent(plot)}&group=${encodeURIComponent(group)}`),
};

// ---------------------------------------------------------------------------------------------
// Device workspace (one device's materials, notebooks, figures and analyses)

export interface ColumnProfile {
  name: string;
  unit?: string | null;
  type?: string;
  min?: number;
  max?: number;
  distinct?: number;
  values?: (string | number)[];
}

export interface DatasetProfile extends MaterialDataset {
  columns?: ColumnProfile[];
  analysis?: string | null;
}

export interface TrainingRun {
  label: string;
  locator: string;
  section: string;
  total_epochs: number;
  units: Record<string, string>;
  points: ({ epoch: number } & Record<string, number>)[];
}

export interface NotebookInfo {
  path: string;
  title: string;
  intro: string;
  sections: { heading: string; locator: string; markdown: string }[];
  outputs: { heading: string; locator: string; text: string }[];
  training: TrainingRun[];
  parameter_counts: number[];
}

export interface FigureInfo {
  id: string;
  path: string;
  locator: string;
  section: string;
  caption: string;
  source: 'notebook' | 'materials';
}

export interface DeviceWorkspace extends Omit<MaterialDevice, 'datasets'> {
  datasets: DatasetProfile[];
  notebooks: NotebookInfo[];
  figures: FigureInfo[];
}

export interface AnalysisResult {
  dataset: string;
  group: string;
  title: string;
  method: string;
  source: string;
  definition: string;
  params: Record<string, number | string>;
  options: Record<string, (number | string)[]>;
  table: { columns: string[]; rows: (string | number | null)[][] };
  curves?: { name: string; x: string; points: [number, number][] }[];
}

export const workspaceApi = {
  device: (id: string) => api<DeviceWorkspace>(`/api/materials/devices/${encodeURIComponent(id)}`),
  analysis: (dataset: string, group: string, params: Record<string, string | number>) => {
    const q = new URLSearchParams({ group, ...Object.fromEntries(Object.entries(params).map(([k, v]) => [k, String(v)])) });
    return api<AnalysisResult>(`/api/materials/datasets/${encodeURIComponent(dataset)}/analysis?${q}`);
  },
};

/** Fetch a binary/text resource with the API headers (works through the Vercel proxy too). */
export async function fetchBlob(path: string): Promise<Blob> {
  const res = await fetch(apiBase + path, { headers: authHeaders() });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.blob();
}

export const figurePath = (id: string) => `/api/materials/figures/${encodeURIComponent(id)}`;
export const exportPath = (dataset: string, group: string) =>
  `/api/materials/datasets/${encodeURIComponent(dataset)}/export?group=${encodeURIComponent(group)}`;

export async function download(path: string, filename: string) {
  const blob = await fetchBlob(path);
  saveBlob(blob, filename);
}

export function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}
