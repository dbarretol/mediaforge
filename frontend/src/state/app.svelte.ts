/** What the page is working on. The jobs live in the server; here there is only a copy. */
import { api, baseName, type Job, type Media, type Tool } from '../api';
import { withMark } from './marks';

/** What was decided about a video. Kept in the browser at each change, so nothing is lost. */
export interface Draft {
  audio: string | null;
  add: boolean;
  offset: number;
  encodeAudio: boolean;
  shortest: boolean;
  container: string;
  cuts: number[];
  exact: boolean;
  outputDir: string | null;
  moments: number[];
}

const BLANK: Draft = {
  audio: null,
  add: false,
  offset: 0,
  encodeAudio: false,
  shortest: false,
  container: '',
  cuts: [],
  exact: false,
  outputDir: null,
  moments: [],
};
const STORED = 'mediaforge:';
const UNDO = 100;

export interface PlayerControls {
  seek(moment: number): void;
  toggle(): void;
  step(pictures: number): void;
}

class AppState {
  tool = $state<Tool>('mux');
  video = $state.raw<Media | null>(null);
  audio = $state.raw<Media | null>(null);
  draft = $state.raw<Draft>(BLANK);
  /** The moment of the picture on the screen. */
  moment = $state(0);
  player = $state.raw<PlayerControls | null>(null);

  recent = $state.raw<string[]>([]);
  jobs = $state.raw<Job[]>([]);
  notice = $state.raw<{ tone: 'info' | 'error'; text: string } | null>(null);
  choices = $state.raw<{ paths: string[]; use: (path: string) => void } | null>(null);
  keysShown = $state(false);
  busy = $state(false);

  /** What the main button does, given by the tool on screen; null when it cannot be done. */
  generate = $state.raw<(() => void) | null>(null);

  #undo = $state.raw<Draft[]>([]);
  #redo = $state.raw<Draft[]>([]);
  #timer: ReturnType<typeof setTimeout> | undefined;

  canUndo = $derived(this.#undo.length > 0);
  canRedo = $derived(this.#redo.length > 0);

  async start(): Promise<void> {
    await this.attempt(async () => {
      this.recent = await api.recent();
      await this.refresh();
      const asked = new URLSearchParams(location.search).get('open');
      if (asked) await this.open(asked);
    });
  }

  /** Do something that can fail, and say so if it does. */
  async attempt(work: () => Promise<void>): Promise<void> {
    try {
      await work();
    } catch (error) {
      this.notice = { tone: 'error', text: (error as Error).message };
    }
  }

  say(text: string): void {
    this.notice = { tone: 'info', text };
  }

  // --- The video ---

  async open(path: string): Promise<void> {
    this.busy = true;
    try {
      const video = await api.open(path);
      if (!video.picture && !video.sounds.length)
        throw new Error(`${video.name} has no video or audio.`);
      if (!video.picture) this.tool = 'transcribe';
      this.audio = null;
      this.moment = 0;
      this.video = video;
      this.draft = { ...BLANK, ...this.#stored(video.path) };
      this.#undo = [];
      this.#redo = [];
      this.notice = null;
      this.recent = await api.recent();
      const { audio } = this.draft;
      // It may have been moved since the last time.
      if (audio) this.audio = await api.open(audio, true).catch(() => null);
    } finally {
      this.busy = false;
    }
  }

  close(): void {
    this.video = null;
    this.audio = null;
    this.draft = BLANK;
    this.generate = null;
    this.notice = null;
    history.replaceState(null, '', location.pathname);
  }

  async openAudio(path: string): Promise<void> {
    const audio = await api.open(path, true);
    if (!audio.sounds.length) throw new Error(`${audio.name} has no audio.`);
    this.audio = audio;
    this.change({ audio: audio.path });
  }

  async openCuts(path: string): Promise<void> {
    const cuts = await api.openCuts(path);
    if (this.video?.path !== cuts.video) await this.open(cuts.video);
    this.tool = 'split';
    this.change({ cuts: cuts.breakpoints, exact: cuts.exact, outputDir: cuts.output_dir });
  }

  async pickVideo(): Promise<void> {
    const [path] = await api.pick('video');
    if (path) await this.open(path);
  }

  async drop(file: File): Promise<void> {
    const kind = /\.ya?ml$/i.test(file.name)
      ? 'cuts'
      : file.type.startsWith('audio/') && this.video?.picture
        ? 'sound'
        : 'video';
    const use = (path: string) =>
      this.attempt(() => {
        if (kind === 'cuts') return this.openCuts(path);
        if (kind === 'video') return this.open(path);
        this.tool = 'mux';
        return this.openAudio(path);
      });
    this.busy = true;
    let found: string[];
    try {
      found = await api.dropped(file);
    } finally {
      this.busy = false;
    }
    if (!found.length) throw new Error(`${file.name} was not found. Choose it with the button.`);
    if (found.length > 1) this.choices = { paths: found, use };
    else await use(found[0]);
  }

  // --- The draft ---

  change(part: Partial<Draft>): void {
    this.#undo = [...this.#undo, this.draft].slice(-UNDO);
    this.#redo = [];
    this.#put({ ...this.draft, ...part });
  }

  undo(): void {
    const before = this.#undo.at(-1);
    if (!before) return;
    this.#undo = this.#undo.slice(0, -1);
    this.#redo = [...this.#redo, this.draft];
    this.#put(before);
  }

  redo(): void {
    const after = this.#redo.at(-1);
    if (!after) return;
    this.#redo = this.#redo.slice(0, -1);
    this.#undo = [...this.#undo, this.draft];
    this.#put(after);
  }

  /** The moments the tool on screen marks: cuts, or snapshots. */
  get marks(): number[] {
    if (this.tool === 'split') return this.draft.cuts;
    return this.tool === 'snapshots' ? this.draft.moments : [];
  }

  setMarks(marks: number[]): void {
    if (this.tool === 'split') this.change({ cuts: marks });
    if (this.tool === 'snapshots') this.change({ moments: marks });
  }

  mark(): void {
    const marks = withMark(this.marks, this.moment);
    if (marks !== this.marks) this.setMarks(marks);
  }

  #put(draft: Draft): void {
    if (draft.audio !== this.audio?.path) {
      this.audio = null;
      const { audio } = draft;
      if (audio) {
        void this.attempt(async () => {
          const media = await api.open(audio, true);
          if (this.draft.audio === audio) this.audio = media;
        });
      }
    }
    this.draft = draft;
    if (!this.video) return;
    try {
      localStorage.setItem(STORED + this.video.path, JSON.stringify(draft));
    } catch {
      // Without room or permission to keep it, the page still works.
    }
  }

  #stored(path: string): Partial<Draft> {
    try {
      return JSON.parse(localStorage.getItem(STORED + path) ?? '{}');
    } catch {
      return {};
    }
  }

  async clearRecent(): Promise<void> {
    await api.clearRecent();
    this.recent = [];
    for (const key of Object.keys(localStorage)) {
      if (key.startsWith(STORED)) localStorage.removeItem(key);
    }
  }

  // --- Jobs ---

  async run(tool: Tool | 'lookup', body: object): Promise<void> {
    await this.attempt(async () => {
      await api.run(tool, body);
      this.notice = null;
      await this.refresh();
    });
  }

  async refresh(): Promise<void> {
    clearTimeout(this.#timer);
    try {
      this.jobs = await api.jobs();
    } finally {
      const active = this.jobs.some((j) => j.state === 'waiting' || j.state === 'working');
      if (active) this.#timer = setTimeout(() => this.attempt(() => this.refresh()), 400);
    }
  }

  /** Send the original of an archived video to the Recycle Bin. */
  async letGo(job: Job): Promise<void> {
    await this.attempt(async () => {
      // While it plays, Windows would not let it go.
      if (job.original?.path === this.video?.path) this.close();
      await api.letGo(job.id);
      this.recent = await api.recent();
    });
    await this.attempt(() => this.refresh());
  }

  jobName(job: Job): string {
    if (job.tool === 'archive' || job.tool === 'lookup') return job.title;
    return job.outputs.length === 1 ? baseName(job.outputs[0]) : job.title;
  }
}

export const app = new AppState();
