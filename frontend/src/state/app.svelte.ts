/** What the page is working on. The jobs live in the server; here there is only a copy. */
import {
  api,
  baseName,
  folderOf,
  type Job,
  type Media,
  type SpeakPlan,
  type Stems,
  type Tool,
  type Transcript,
} from '../api';
import { withMark } from './marks';
import { freshOptions } from './options';
import { Review } from './review.svelte';
import { Script } from './script.svelte';
import { isText, toolAfterOpening } from './tools';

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
/** Which transcript goes with a video, when it is not the one beside it. */
const CHOSEN = `${STORED}transcript:`;
const UNDO = 100;

export interface PlayerControls {
  seek(moment: number): void;
  toggle(): void;
  play(): void;
  pause(): void;
  step(pictures: number): void;
}

/** What the main button does. Without `run`, `why` says what is missing. */
export interface Action {
  label: string;
  run: (() => void) | null;
  why?: string;
}

/** Where the person is, for the Back button of the browser and for reloading the page. */
export type Place =
  | { video: string; tool: Tool | null }
  /** The path of the text, or null if it is typed. */
  | { text: string | null };

class AppState {
  /** Null while it is being chosen. */
  tool = $state<Tool | null>(null);
  video = $state.raw<Media | null>(null);
  audio = $state.raw<Media | null>(null);
  draft = $state.raw<Draft>(BLANK);
  options = $state(freshOptions());
  /** The text on the screen, to read it aloud. There is no video then. */
  script = $state.raw<Script | null>(null);
  /** How long that text takes. */
  plan = $state.raw<SpeakPlan | null>(null);
  /** The transcript on the screen, while it is read or corrected. */
  review = $state.raw<Review | null>(null);
  /** The moment of the picture on the screen. */
  moment = $state(0);
  player = $state.raw<PlayerControls | null>(null);

  recent = $state.raw<string[]>([]);
  jobs = $state.raw<Job[]>([]);
  notice = $state.raw<{ tone: 'info' | 'error'; text: string } | null>(null);
  choices = $state.raw<{ paths: string[]; use: (path: string) => void } | null>(null);
  keysShown = $state(false);
  busy = $state(false);

  /** Given by the tool on screen. */
  action = $state.raw<Action | null>(null);
  /** Whether the page knows what there was when it was opened. */
  ready = $state(false);
  /** How many times something was asked for. */
  launched = $state(0);
  results = $derived(this.jobs.filter((j) => j.tool !== 'preview'));

  #undo = $state.raw<Draft[]>([]);
  #redo = $state.raw<Draft[]>([]);
  #timer: ReturnType<typeof setTimeout> | undefined;

  canUndo = $derived(this.review ? this.review.canUndo : this.#undo.length > 0);
  canRedo = $derived(this.review ? this.review.canRedo : this.#redo.length > 0);

  async start(): Promise<void> {
    await this.attempt(async () => {
      this.recent = await api.recent();
      await this.refresh();
      const place: Place | null = history.state;
      const asked = new URLSearchParams(location.search).get('open');
      if (place) await this.visit(place);
      else if (asked) await this.open(asked);
    });
    this.ready = true;
  }

  /** Where the Back and Forward buttons of the browser lead. */
  async visit(place: Place | null): Promise<void> {
    if (!place) await this.close();
    else if ('text' in place) {
      if (!this.script || (this.script.file?.path ?? null) !== place.text)
        await this.write(place.text);
    } else if (place.video !== this.video?.path) await this.open(place.video, place.tool);
    else if (await this.leaveReview()) this.tool = place.tool;
  }

  /** The action of a tool, for as long as the effect that gives it lasts. */
  offer(action: Action): () => void {
    this.action = action;
    return () => {
      if (this.action === action) this.action = null;
    };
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

  /** Without `tool`, it goes on with the one in use, or asks which. */
  async open(path: string, tool?: Tool | null): Promise<void> {
    if (isText(path)) return this.write(path);
    if (!(await this.leaveReview())) return;
    this.busy = true;
    try {
      const video = await api.open(path);
      if (!video.picture && !video.sounds.length)
        throw new Error(`${video.name} has no video or audio.`);
      this.tool = toolAfterOpening(video, tool, this.video && this.tool);
      this.audio = null;
      this.moment = 0;
      this.video = video;
      this.foundStems = [];
      this.chosenStems = '';
      this.script = null;
      this.draft = { ...BLANK, ...this.#stored(video.path) };
      this.options = freshOptions();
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

  /** Show a text to read it aloud: that of a file or, without it, the one typed last. */
  async write(path: string | null = null): Promise<void> {
    if (!(await this.leaveReview())) return;
    this.busy = true;
    try {
      const file = path === null ? null : await api.openText(path);
      await this.close();
      this.script = new Script(file);
      if (file) this.recent = await api.recent();
    } finally {
      this.busy = false;
    }
  }

  async close(): Promise<void> {
    if (!(await this.leaveReview())) return;
    this.script = null;
    this.video = null;
    this.tool = null;
    this.audio = null;
    this.draft = BLANK;
    this.notice = null;
  }

  async openAudio(path: string): Promise<void> {
    const audio = await api.open(path, true);
    if (!audio.sounds.length) throw new Error(`${audio.name} has no audio.`);
    this.audio = audio;
    this.change({ audio: audio.path });
  }

  async openCuts(path: string): Promise<void> {
    const cuts = await api.openCuts(path);
    if (this.video?.path !== cuts.video) await this.open(cuts.video, 'split');
    this.tool = 'split';
    this.change({ cuts: cuts.breakpoints, exact: cuts.exact, outputDir: cuts.output_dir });
  }

  // --- Its transcript ---

  /** The transcript last chosen for the video or, if it is not there, the one beside it. */
  async findTranscript(): Promise<Transcript | null> {
    const path = this.video?.path;
    if (!path) return null;
    const chosen = localStorage.getItem(CHOSEN + path);
    const found = chosen && (await api.openTranscript(path, chosen).catch(() => null));
    return found || api.openTranscript(path, null);
  }

  async openReview(chosen?: string): Promise<void> {
    const path = this.video?.path;
    if (!path || !(await this.leaveReview())) return;
    const found = chosen ? await api.openTranscript(path, chosen) : await this.findTranscript();
    if (!found) throw new Error('There is no transcript beside this file.');
    if (chosen) {
      try {
        localStorage.setItem(CHOSEN + path, chosen);
      } catch {
        // Only the next time, it has to be chosen again.
      }
    }
    if (this.video?.path !== path) return;
    this.tool = 'transcribe';
    this.review = new Review(path, found);
  }

  async reviewJob(job: Job): Promise<void> {
    if (!job.source) return;
    if (this.video?.path !== job.source) await this.open(job.source, 'transcribe');
    if (this.video?.path !== job.source) return;
    await this.openReview(job.outputs[0]);
  }

  /** False if something could not be saved: the page then stays, and says why. */
  async leaveReview(): Promise<boolean> {
    if (this.review && !(await this.review.flush())) return false;
    this.review = null;
    return true;
  }

  async pickFile(): Promise<void> {
    const [path] = await api.pick('any');
    if (path) await this.open(path);
  }

  async drop(file: File): Promise<void> {
    const kind = /\.ya?ml$/i.test(file.name)
      ? 'cuts'
      : file.type.startsWith('audio/') && this.video?.picture && !this.video.still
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
    if (this.review) {
      this.review.undo();
      return;
    }
    const before = this.#undo.at(-1);
    if (!before) return;
    this.#undo = this.#undo.slice(0, -1);
    this.#redo = [...this.#redo, this.draft];
    this.#put(before);
  }

  redo(): void {
    if (this.review) {
      this.review.redo();
      return;
    }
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

  /** Show a cutout beside its picture. */
  async compare(job: Job): Promise<void> {
    if (job.source && this.video?.path !== job.source) await this.open(job.source);
  }

  // --- The parts of the song on the screen ---

  /** What there is beside the song or in the folder chosen, the last one first. */
  foundStems = $state.raw<Stems[]>([]);
  /** The ones on the screen, by their last file. Empty for the last ones made. */
  chosenStems = $state('');
  stems = $derived(
    this.tool === 'stems' && this.video
      ? (this.foundStems.find((one) => one.files.at(-1) === this.chosenStems) ?? this.foundStems[0])
      : undefined,
  );

  async findStems(): Promise<void> {
    const song = this.video?.path;
    if (!song) return;
    const { parts, format, outputDir } = this.options.stems;
    const [{ results }] = await api.foundStems([song], parts, format, outputDir);
    if (this.video?.path !== song) return;
    // Something new is what the person wants to see.
    if (results[0]?.modified !== this.foundStems[0]?.modified) this.chosenStems = '';
    this.foundStems = results;
  }

  /** Show what a job separated, with its waves. */
  async showStems(job: Job): Promise<void> {
    if (!job.source) return;
    if (this.video?.path !== job.source) await this.open(job.source, 'stems');
    else if (await this.leaveReview()) this.tool = 'stems';
    if (this.video?.path !== job.source) return;
    const folder = folderOf(job.outputs[0]);
    this.options.stems.outputDir = folder === folderOf(job.source) ? null : folder;
    await this.findStems();
    this.chosenStems = job.outputs.at(-1) ?? '';
  }

  async run(tool: Tool | 'speak' | 'dialogue' | 'lookup', body: object): Promise<void> {
    await this.attempt(async () => {
      await api.run(tool, body);
      this.notice = null;
      await this.refresh();
      this.launched += 1;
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
      if (job.original?.path === this.video?.path) await this.close();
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
