/**
 * Sound played apart from the picture, moved in time by an offset.
 *
 * Two media elements side by side start tens of milliseconds apart, too much to judge an offset
 * by ear. Here the server gives the sound in pieces, and each is scheduled on the audio clock at
 * the moment its picture is shown.
 */

export const PIECE = 10; // seconds
const RATE = 48_000;
/** Pictures looked at to measure it: one alone can be shown early or late. */
const LOOKED_AT = 9;
const KEPT = 8;

export interface Source {
  path: string;
  stream: number;
  duration: number;
  /** Seconds the sound is delayed. */
  offset: number;
}

/** When a picture is shown: `moment` of the video, at `at` of the clock of the page, in ms. */
interface Shown {
  moment: number;
  at: number;
}

/** The pieces to schedule at a moment of the video: the one being heard and the next. */
export function piecesAt(moment: number, offset: number, duration: number): number[] {
  const heard = moment - offset;
  const first = Math.max(0, Math.floor(heard / PIECE));
  return [first, first + 1].filter((n) => n * PIECE < duration && n * PIECE < heard + PIECE);
}

export function median(values: number[]): number {
  return [...values].sort((a, b) => a - b)[values.length >> 1];
}

/** Two channels out of 16-bit samples that alternate. */
export function channels(samples: Int16Array): [Float32Array, Float32Array] {
  const size = Math.floor(samples.length / 2);
  const left = new Float32Array(size);
  const right = new Float32Array(size);
  for (let i = 0; i < size; i++) {
    left[i] = samples[2 * i] / 32_768;
    right[i] = samples[2 * i + 1] / 32_768;
  }
  return [left, right];
}

export class OffsetSound {
  #context: AudioContext;
  #out: GainNode;
  #source: Source | null = null;
  #pieces = new Map<number, Promise<AudioBuffer | null>>();
  #playing = new Map<number, { node: AudioBufferSourceNode; started: boolean }>();
  /** The clock of the audio when moment 0 of the video would be shown, as last scheduled. */
  #zero: number | null = null;
  #measured: number[] = [];
  /** Beyond this difference, in seconds, the sound is scheduled again. It is for the lips: without
   *  a picture the clock is less regular, and more is allowed. */
  tolerance = 0.008;
  onProblem: (message: string) => void = () => {};

  constructor(context: AudioContext, out: AudioNode) {
    this.#context = context;
    this.#out = context.createGain();
    this.#out.connect(out);
  }

  set source(source: Source | null) {
    const before = this.#source;
    if (before?.path !== source?.path || before?.stream !== source?.stream) this.#pieces.clear();
    this.#source = source;
    this.stop();
    if (source) void this.#piece(source, 0);
  }

  /** Have ready what is heard at a moment, so that playing does not start in silence. */
  prepare(moment: number): void {
    if (!this.#source) return;
    const { offset, duration } = this.#source;
    for (const n of piecesAt(moment, offset, duration)) void this.#piece(this.#source, n);
  }

  stop(): void {
    // One that is still being read has not started, and the browser refuses to stop it.
    for (const { node, started } of this.#playing.values()) if (started) node.stop();
    this.#playing.clear();
    this.#zero = null;
    this.#measured = [];
  }

  /** Called for each picture shown while the video plays. */
  follow(shown: Shown): void {
    const source = this.#source;
    const zero = this.#audioTime(shown.at) - shown.moment;
    if (!source || !Number.isFinite(zero)) return;
    this.#measured.push(zero);
    if (this.#measured.length >= LOOKED_AT) {
      const measured = median(this.#measured);
      this.#measured = [];
      if (this.#zero !== null && Math.abs(measured - this.#zero) > this.tolerance) {
        this.stop();
        this.#zero = measured;
      }
    }
    this.#zero ??= zero;
    for (const n of piecesAt(shown.moment, source.offset, source.duration)) {
      if (this.#playing.has(n)) continue;
      const start = this.#zero + source.offset + n * PIECE;
      const node = this.#context.createBufferSource();
      const entry = { node, started: false };
      this.#playing.set(n, entry);
      node.connect(this.#out);
      void this.#piece(source, n).then((buffer) => {
        if (this.#playing.get(n) !== entry) return; // stopped while it was read
        if (!buffer) return;
        node.buffer = buffer;
        const late = Math.max(0, this.#context.currentTime + 0.005 - start);
        if (late >= buffer.duration) return;
        node.start(start + late, late);
        entry.started = true;
      });
    }
  }

  /** The time of the audio clock that is heard at a time of the page's clock. */
  #audioTime(at: number): number {
    const { contextTime, performanceTime } = this.#context.getOutputTimestamp();
    if (!contextTime || !performanceTime) return Number.NaN; // it has not started yet
    return contextTime + (at - performanceTime) / 1000;
  }

  #piece(source: Source, n: number): Promise<AudioBuffer | null> {
    const known = this.#pieces.get(n);
    if (known) return known;
    const made = this.#read(source, n).catch((error: Error) => {
      this.#pieces.delete(n);
      this.onProblem(error.message);
      return null;
    });
    this.#pieces.set(n, made);
    const oldest = this.#pieces.keys().next().value;
    if (this.#pieces.size > KEPT && oldest !== undefined) this.#pieces.delete(oldest);
    return made;
  }

  async #read(source: Source, n: number): Promise<AudioBuffer | null> {
    const query = new URLSearchParams({
      path: source.path,
      stream: String(source.stream),
      start: String(n * PIECE),
      length: String(PIECE),
    });
    const answer = await fetch(`/api/sound?${query}`);
    if (!answer.ok) throw new Error('The sound could not be read.');
    const [left, right] = channels(new Int16Array(await answer.arrayBuffer()));
    if (!left.length) return null;
    const buffer = this.#context.createBuffer(2, left.length, RATE);
    buffer.getChannelData(0).set(left);
    buffer.getChannelData(1).set(right);
    return buffer;
  }
}
