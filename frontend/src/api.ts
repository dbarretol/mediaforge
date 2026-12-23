/** The server's API. Files are named by their path. */

export interface Sound {
  index: number;
  codec: string;
  channels: number;
  duration: number;
  /** Whether the browser plays it inside the video. */
  heard: boolean;
}

export interface Media {
  path: string;
  name: string;
  folder: string;
  size: number;
  duration: number;
  picture: { codec: string; width: number; height: number; rate: number } | null;
  sounds: Sound[];
}

export interface Job {
  id: number;
  tool: 'mux' | 'split' | 'sheet' | 'snapshots' | 'preview';
  title: string;
  state: 'waiting' | 'working' | 'done' | 'failed' | 'cancelled';
  progress: number;
  error: string;
  outputs: string[];
}

export interface MuxPlan {
  out: string;
  exists: boolean;
  notes: string[];
}

export interface SplitPlan {
  folder: string;
  exists: boolean;
  notes: string[];
  parts: { name: string; start: number; end: number; asked: number }[];
}

export interface Cuts {
  video: string;
  breakpoints: number[];
  exact: boolean;
  output_dir: string | null;
}

export type PickKind = 'video' | 'videos' | 'sound' | 'cuts' | 'folder';

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  let answer: Response;
  try {
    answer = await fetch(`/api/${path}`, {
      method,
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new Error('The server does not answer. Start mediaforge again.');
  }
  const data = await answer.json().catch(() => null);
  if (answer.ok) return data as T;
  // A list, instead of a sentence, is FastAPI saying that a value is out of its limits.
  const detail = data?.detail;
  if (typeof detail === 'string') throw new Error(detail);
  throw new Error(detail?.[0]?.msg ?? 'The server had an unexpected problem.');
}

export const api = {
  pick: (kind: PickKind) => call<string[]>('POST', 'pick', { kind }),
  dropped: (file: File) =>
    call<string[]>('POST', 'dropped', {
      name: file.name,
      size: file.size,
      modified: file.lastModified / 1000,
    }),
  recent: () => call<string[]>('GET', 'recent'),
  clearRecent: () => call<null>('DELETE', 'recent'),
  open: (path: string) => call<Media>('POST', 'open', { path }),
  videos: (paths: string[]) => call<string[]>('POST', 'videos', { paths }),
  preview: (path: string) => call<Job>('POST', 'preview', { path }),
  reveal: (path: string) => call<null>('POST', 'reveal', { path }),
  muxPlan: (body: object) => call<MuxPlan>('POST', 'mux/plan', body),
  splitPlan: (body: object) => call<SplitPlan>('POST', 'split/plan', body),
  saveCuts: (body: object) => call<{ path: string }>('POST', 'cuts/save', body),
  openCuts: (path: string) => call<Cuts>('POST', 'cuts/open', { path }),
  run: (tool: 'mux' | 'split' | 'sheet' | 'snapshots', body: object) =>
    call<Job | Job[]>('POST', tool, body),
  jobs: () => call<Job[]>('GET', 'jobs'),
  cancel: (id: number) => call<null>('POST', `jobs/${id}/cancel`),
  forget: () => call<null>('DELETE', 'jobs'),
};

export const fileUrl = (path: string) => `/api/file?path=${encodeURIComponent(path)}`;
export const previewUrl = (path: string) => `/api/preview?path=${encodeURIComponent(path)}`;
export const pictureUrl = (job: number) => `/api/jobs/${job}/picture`;
export const baseName = (path: string) => path.split(/[\\/]/).pop() ?? path;
