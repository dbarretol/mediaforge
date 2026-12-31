/** A transcript that is being corrected. Each change is saved by itself, and can be undone. */
import { api, type Transcript } from '../api';
import { type Paragraphs, placeAt } from './transcript';

interface Text {
  paragraphs: Paragraphs;
  names: Record<number, string>;
}

const WAIT = 600;
const UNDO = 200;

export class Review {
  readonly recording: string;
  readonly transcript: Transcript;
  text = $state.raw<Text>({ paragraphs: [], names: {} });
  /** The files that were edited outside. Until the person agrees, nothing is written over them. */
  changed = $state.raw<string[]>([]);
  /** Why the last change could not be saved. */
  problem = $state('');
  /** Whether there is something that is not saved yet. */
  pending = $state(false);
  /** The paragraph that is being corrected. */
  editing = $state<number | null>(null);

  #version: string;
  #agreed = false;
  #timer: ReturnType<typeof setTimeout> | undefined;
  #saving: Promise<boolean> | null = null;
  #undo = $state.raw<Text[]>([]);
  #redo = $state.raw<Text[]>([]);
  canUndo = $derived(this.#undo.length > 0);
  canRedo = $derived(this.#redo.length > 0);
  /** Nothing can be corrected until the person says what to do with what was edited outside. */
  locked = $derived(this.changed.length > 0 && !this.problem);

  constructor(recording: string, transcript: Transcript) {
    this.recording = recording;
    this.transcript = transcript;
    this.text = { paragraphs: transcript.paragraphs, names: transcript.names };
    this.changed = transcript.changed;
    this.#version = transcript.version;
  }

  change(part: Partial<Text>): void {
    if (this.locked) return;
    const next = { ...this.text, ...part };
    if (next.paragraphs === this.text.paragraphs && next.names === this.text.names) return;
    this.#undo = [...this.#undo, this.text].slice(-UNDO);
    this.#redo = [];
    this.#put(next);
  }

  undo(): void {
    const before = this.#undo.at(-1);
    if (!before) return;
    this.#undo = this.#undo.slice(0, -1);
    this.#redo = [...this.#redo, this.text];
    this.#put(before);
  }

  redo(): void {
    const after = this.#redo.at(-1);
    if (!after) return;
    this.#redo = this.#redo.slice(0, -1);
    this.#undo = [...this.#undo, this.text];
    this.#put(after);
  }

  /** Correct the paragraph that is heard at a moment. */
  edit(moment: number): void {
    if (!this.locked) this.editing = placeAt(this.text.paragraphs, moment)?.p ?? 0;
  }

  /** Write over what was edited outside. */
  agree(): void {
    this.#agreed = true;
    this.changed = [];
    if (this.pending) void this.flush();
  }

  /** Save now what is not saved yet. False if it could not be done. */
  async flush(): Promise<boolean> {
    clearTimeout(this.#timer);
    // What changes while it saves is saved after it.
    while (this.pending) {
      this.#saving ??= this.#save().finally(() => {
        this.#saving = null;
      });
      if (!(await this.#saving)) return false;
    }
    return true;
  }

  async #save(): Promise<boolean> {
    const sent = this.text;
    const { path, file } = this.transcript;
    try {
      const saved = await api.saveTranscript({
        path,
        version: this.#version,
        ...sent,
        overwrite: this.#agreed,
      });
      this.#version = saved.version;
      this.#agreed = false;
      this.changed = [];
      this.problem = '';
      if (this.text === sent) this.pending = false;
      return true;
    } catch (error) {
      this.problem = (error as Error).message;
      const now = await api.openTranscript(this.recording, file).catch(() => null);
      // If its version is another one, there is nothing to agree to: it has to be opened again.
      this.changed = now?.version === this.#version ? now.changed : [];
      return false;
    }
  }

  #put(text: Text): void {
    this.text = text;
    this.pending = true;
    clearTimeout(this.#timer);
    this.#timer = setTimeout(() => void this.flush(), WAIT);
  }

  /** Forget what could not be saved. */
  discard(): void {
    clearTimeout(this.#timer);
    this.pending = false;
  }
}
