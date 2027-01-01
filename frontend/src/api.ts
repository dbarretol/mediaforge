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
  /** Whether it is a picture, and not a video. */
  still: boolean;
  picture: { codec: string; width: number; height: number; rate: number } | null;
  sounds: Sound[];
}

export type Tool =
  'mux' | 'split' | 'sheet' | 'snapshots' | 'transcribe' | 'stems' | 'archive' | 'cutout';

export interface Job {
  id: number;
  tool: Tool | 'speak' | 'dialogue' | 'lookup' | 'models' | 'preview';
  title: string;
  /** The file it works on. */
  source: string | null;
  state: 'waiting' | 'working' | 'done' | 'failed' | 'cancelled';
  /** What it is doing now, if it has several steps. */
  stage: string;
  progress: number;
  error: string;
  outputs: string[];
  notes: string[];
  /** What was compared with the original, or empty if nothing was. */
  checked: string;
  /** What a person should look at in the result. */
  warnings: string[];
  /** How a cutout was made: `drawn` if only what a person drew around was looked at. */
  cutout: { model: CutoutModel; drawn: boolean } | null;
  /** What read a text aloud. A conversation has both voices. */
  speech: { model: SpeakModel; voice: Voice | null } | null;
  /** The archived video, while it can still be deleted. */
  original: { path: string; size: number } | null;
}

/** What turns speech into text. */
export type SpeechModel = 'parakeet' | 'cohere';

/** What tells the subject of a picture from its background. */
export type CutoutModel = 'birefnet' | 'rmbg';

/** What to get from a song: the voice and all the rest, or each instrument. */
export type Parts = 'voice' | 'instruments';

/** The parts of a song, made before. */
export interface Stems {
  /** The voice is the first. The last one is never shared with another result. */
  files: string[];
  parts: Parts;
  kind: 'wav' | 'flac' | 'm4a';
  /** Later ones are numbered from 2. */
  number: number;
  /** In seconds. */
  modified: number;
}

/** The song and its parts: the loudest of each part of its time, from 0 to 1. */
export interface Waves {
  /** The track of the song that was separated. */
  stream: number;
  sounds: number[][];
}

/** What separates the voice of a song from its music. */
export type StemModel = 'demucs';

/** What reads a text aloud. */
export type SpeakModel = 'piper' | 'kokoro';
export type Voice = 'man' | 'woman';

export interface Defaults {
  archive_dir: string;
  /** In bytes: what is not on this computer yet, and what the model itself takes on it. */
  models: Record<SpeechModel, { to_download: number; to_download_speakers: number; size: number }>;
  /** Bytes that all the speech models take on this computer. */
  models_size: number;
  /** `licence` is what to know before downloading it, or empty. */
  cutout_models: Record<CutoutModel, { to_download: number; size: number; licence: string }>;
  stem_models: Record<StemModel, { to_download: number; size: number; licence: string }>;
  voices: Record<SpeakModel, Record<Voice, { to_download: number; size: number }>>;
  /** Whether the part that speaks, which is apart, is installed. */
  can_speak: boolean;
  /** Where the speech of a text without a file goes. */
  speech_dir: string;
}

export interface TextFile {
  path: string;
  name: string;
  folder: string;
  text: string;
}

export interface SpeakPlan {
  words: number;
  seconds: number;
  /** Whether it is so long that the person is asked first. */
  long: boolean;
  /** Seconds that each model may take to make it. */
  work: Record<SpeakModel, number>;
  /** The paragraphs as the voice gets them. */
  said: string[];
}

/** Who says what, in a conversation. */
export interface Said {
  voice: Voice;
  text: string;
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

/** Start, end, text, confidence and speaker. */
export type Word = [number, number, string, number | null, number | null];

export interface Transcript {
  /** Of the file with the data, which names it when it is saved. */
  path: string;
  /** The Markdown. */
  file: string;
  version: string;
  /** Files that were edited outside: saving would undo that. */
  changed: string[];
  /** Whether the time of each word is known, or only that of each paragraph. */
  exact: boolean;
  subtitles: boolean;
  names: Record<number, string>;
  paragraphs: Word[][];
  /** As the model wrote them. */
  original: Word[][];
}

/** The files that a tool can take several of. */
export type FileKind = 'videos' | 'recordings' | 'songs' | 'pictures';
export type PickKind = FileKind | 'any' | 'sound' | 'cuts' | 'transcript' | 'folder';

async function ask(method: string, path: string, body?: unknown): Promise<Response> {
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
  if (answer.ok) return answer;
  const data = await answer.json().catch(() => null);
  // A list, instead of a sentence, is FastAPI saying that a value is out of its limits.
  const detail = data?.detail;
  if (typeof detail === 'string') throw new Error(detail);
  throw new Error(detail?.[0]?.msg ?? 'The server had an unexpected problem.');
}

const call = async <T>(method: string, path: string, body?: unknown): Promise<T> =>
  (await ask(method, path, body)).json().catch(() => null);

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
  videos: (paths: string[], kind: FileKind, deep: boolean) =>
    call<string[]>('POST', 'videos', { paths, kind, deep }),
  preview: (path: string) => call<Job>('POST', 'preview', { path }),
  reveal: (path: string) => call<null>('POST', 'reveal', { path }),
  muxPlan: (body: object) => call<MuxPlan>('POST', 'mux/plan', body),
  splitPlan: (body: object) => call<SplitPlan>('POST', 'split/plan', body),
  saveCuts: (body: object) => call<{ path: string }>('POST', 'cuts/save', body),
  openCuts: (path: string) => call<Cuts>('POST', 'cuts/open', { path }),
  openText: (path: string) => call<TextFile>('POST', 'text/open', { path }),
  speakPlan: (text: string) => call<SpeakPlan>('POST', 'speak/plan', { text }),
  dialoguePlan: (turns: Said[], pause: number) =>
    call<SpeakPlan>('POST', 'dialogue/plan', { turns, pause }),
  /** `speakers` has the voice of each name, if the script has names. */
  readScript: (text: string) =>
    call<{ turns: Said[]; speakers: Record<string, Voice> }>('POST', 'dialogue/script', { text }),
  sayTurn: async (model: SpeakModel, voice: Voice, text: string) =>
    (await ask('POST', 'dialogue/turn', { model, voice, text })).blob(),
  pronunciations: () => call<{ text: string }>('GET', 'pronunciations'),
  savePronunciations: (text: string) => call<null>('POST', 'pronunciations', { text }),
  run: (tool: Tool | 'speak' | 'dialogue' | 'lookup', body: object) =>
    call<Job | Job[]>('POST', tool, body),
  defaults: () => call<Defaults>('GET', 'defaults'),
  downloadModels: (model: SpeechModel | CutoutModel | StemModel, speakers = false) =>
    call<Job>('POST', 'models/download', { model, speakers }),
  downloadVoice: (model: SpeakModel, voice: Voice) =>
    call<Job>('POST', 'models/download', { model, voice }),
  removeVoice: (model: SpeakModel, voice: Voice) =>
    call<{ size: number; freed: number }>('POST', 'models/remove', { model, voice }),
  /** Only one, or all the speech models. */
  removeModels: (model: SpeechModel | CutoutModel | StemModel | null) =>
    call<{ size: number; freed: number }>('POST', 'models/remove', { model }),
  /** A smaller copy of a speech saved as WAV. */
  asM4a: (id: number) => call<Job>('POST', `jobs/${id}/m4a`),
  /** What was separated before, the last one first, and the number that the next one would get. */
  foundStems: (songs: string[], parts: Parts, format: Stems['kind'], output_dir: string | null) =>
    call<{ song: string; number: number; results: Stems[] }[]>('POST', 'stems/found', {
      songs,
      parts,
      format,
      output_dir,
    }),
  waves: (song: string, files: string[], track: number) =>
    call<Waves>('POST', 'stems/waves', { song, files, track }),
  letGo: (id: number) => call<null>('POST', `jobs/${id}/let-go`),
  /** The one chosen or, without it, the one beside the recording: null if there is none. */
  openTranscript: (path: string, transcript: string | null) =>
    call<Transcript | null>('POST', 'transcript/open', { path, transcript }),
  saveTranscript: (body: object) => call<{ version: string }>('POST', 'transcript/save', body),
  jobs: () => call<Job[]>('GET', 'jobs'),
  cancel: (id: number) => call<null>('POST', `jobs/${id}/cancel`),
  forget: () => call<null>('DELETE', 'jobs'),
};

export const fileUrl = (path: string) => `/api/file?path=${encodeURIComponent(path)}`;
export const previewUrl = (path: string) => `/api/preview?path=${encodeURIComponent(path)}`;
export const stillUrl = (path: string) => `/api/still?path=${encodeURIComponent(path)}`;
export const cutoutUrl = (job: number) => `/api/jobs/${job}/cutout`;
export const speechUrl = (job: number) => `/api/jobs/${job}/speech`;
/** One of the parts of a song: the voice is the first. */
export const stemUrl = (job: number, part: number) => `/api/jobs/${job}/stem/${part}`;
export const pictureUrl = (job: number) => `/api/jobs/${job}/picture`;
export const summaryUrl = (job: number) => `/api/jobs/${job}/summary`;
export const folderOf = (path: string) => path.replace(/[\\/][^\\/]*$/, '');
export const baseName = (path: string) => path.split(/[\\/]/).pop() ?? path;
