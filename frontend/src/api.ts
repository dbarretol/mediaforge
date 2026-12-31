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

export type Tool = 'mux' | 'split' | 'sheet' | 'snapshots' | 'transcribe' | 'archive';

export interface Job {
  id: number;
  tool: Tool | 'lookup' | 'models' | 'preview';
  title: string;
  state: 'waiting' | 'working' | 'done' | 'failed' | 'cancelled';
  /** What it is doing now, if it has several steps. */
  stage: string;
  progress: number;
  error: string;
  outputs: string[];
  notes: string[];
  /** The archived video, while it can still be deleted. */
  original: { path: string; size: number } | null;
}

/** What turns speech into text. */
export type SpeechModel = 'parakeet' | 'cohere';

export interface Defaults {
  archive_dir: string;
  /** In bytes: what is not on this computer yet, and what the model itself takes on it. */
  models: Record<SpeechModel, { to_download: number; to_download_speakers: number; size: number }>;
  /** Bytes that all the speech models take on this computer. */
  models_size: number;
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

export type PickKind = 'video' | 'videos' | 'recordings' | 'sound' | 'cuts' | 'folder';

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
  open: (path: string, aside = false) => call<Media>('POST', 'open', { path, aside }),
  videos: (paths: string[], sounds: boolean, deep: boolean) =>
    call<string[]>('POST', 'videos', { paths, sounds, deep }),
  preview: (path: string) => call<Job>('POST', 'preview', { path }),
  reveal: (path: string) => call<null>('POST', 'reveal', { path }),
  muxPlan: (body: object) => call<MuxPlan>('POST', 'mux/plan', body),
  splitPlan: (body: object) => call<SplitPlan>('POST', 'split/plan', body),
  saveCuts: (body: object) => call<{ path: string }>('POST', 'cuts/save', body),
  openCuts: (path: string) => call<Cuts>('POST', 'cuts/open', { path }),
  run: (tool: Tool | 'lookup', body: object) => call<Job | Job[]>('POST', tool, body),
  defaults: () => call<Defaults>('GET', 'defaults'),
  downloadModels: (model: SpeechModel, speakers: boolean) =>
    call<Job>('POST', 'models/download', { model, speakers }),
  /** Only one, or all of them. */
  removeModels: (model: SpeechModel | null) =>
    call<{ size: number; freed: number }>('POST', 'models/remove', { model }),
  letGo: (id: number) => call<null>('POST', `jobs/${id}/let-go`),
  text: async (id: number) => {
    const answer = await fetch(`/api/jobs/${id}/text`);
    if (!answer.ok) throw new Error('The transcript is no longer there.');
    return answer.text();
  },
  jobs: () => call<Job[]>('GET', 'jobs'),
  cancel: (id: number) => call<null>('POST', `jobs/${id}/cancel`),
  forget: () => call<null>('DELETE', 'jobs'),
};

export const fileUrl = (path: string) => `/api/file?path=${encodeURIComponent(path)}`;
export const previewUrl = (path: string) => `/api/preview?path=${encodeURIComponent(path)}`;
export const pictureUrl = (job: number) => `/api/jobs/${job}/picture`;
export const summaryUrl = (job: number) => `/api/jobs/${job}/summary`;
export const baseName = (path: string) => path.split(/[\\/]/).pop() ?? path;
