/** Changes to a transcript. Each one returns a new list, and leaves alone what it does not touch. */
import type { Word } from '../api';

export type Paragraphs = Word[][];
/** A word: its paragraph, and its place there. */
export interface Place {
  p: number;
  w: number;
}

/** Below this, a word is marked. As in the server. */
export const DOUBTFUL = 0.6;

export const textOf = (paragraph: Word[]) => paragraph.map((word) => word[2]).join(' ');

/** The picture on the screen when a word starts can have begun this much before it. */
const PICTURE = 0.05;

/** The last word that has started, or null before the first one. */
export function placeAt(paragraphs: Paragraphs, picture: number): Place | null {
  const moment = picture + PICTURE;
  const p = paragraphs.findLastIndex((paragraph) => paragraph[0][0] <= moment);
  if (p < 0) return null;
  return { p, w: paragraphs[p].findLastIndex((word) => word[0] <= moment) };
}

/** Write a paragraph again. Each line is a paragraph, and with no text there is none. */
export function retext(paragraphs: Paragraphs, p: number, text: string): Paragraphs {
  const lines = text.split('\n').map((line) => line.split(/\s+/).filter(Boolean));
  const filled = lines.filter((line) => line.length);
  const old = paragraphs[p];
  if (filled.length === 1 && filled[0].join(' ') === textOf(old)) return paragraphs;
  const words = retime(old, filled.flat());
  let from = 0;
  const made = filled.map((line) => {
    from += line.length;
    return words.slice(from - line.length, from);
  });
  return paragraphs.toSpliced(p, 1, ...made);
}

/** Words that stay keep their time. The others share that of the words they replace. */
function retime(old: Word[], texts: string[]): Word[] {
  const same = common(
    old.map((word) => word[2]),
    texts,
  );
  const speaker = old[0][4];
  const made: Word[] = [];
  let i = 0;
  let j = 0;
  for (const [nextI, nextJ] of [...same, [old.length, texts.length]]) {
    const added = texts.slice(j, nextJ);
    const gone = old.slice(i, nextI);
    // With nothing replaced, there is only the pause between the words around, if there is one.
    const start = gone[0]?.[0] ?? old[i - 1]?.[1] ?? old[0][0];
    const end = gone.at(-1)?.[1] ?? old[nextI]?.[0] ?? start;
    const each = Math.max(0, end - start) / (added.length || 1);
    added.forEach((text, n) => {
      const [from, to] =
        added.length === gone.length
          ? [gone[n][0], gone[n][1]]
          : [start + n * each, start + (n + 1) * each];
      made.push([from, to, text, 1, speaker]);
    });
    if (nextI < old.length) made.push(old[nextI]);
    i = nextI + 1;
    j = nextJ + 1;
  }
  return made;
}

/** The longest list of words that both have, in order, as pairs of positions. */
function common(a: string[], b: string[]): [number, number][] {
  const width = b.length + 1;
  const best = new Uint32Array((a.length + 1) * width);
  for (let i = a.length - 1; i >= 0; i--) {
    for (let j = b.length - 1; j >= 0; j--) {
      best[i * width + j] =
        a[i] === b[j]
          ? best[(i + 1) * width + j + 1] + 1
          : Math.max(best[(i + 1) * width + j], best[i * width + j + 1]);
    }
  }
  const pairs: [number, number][] = [];
  for (let i = 0, j = 0; i < a.length && j < b.length; ) {
    if (a[i] === b[j]) pairs.push([i++, j++]);
    else if (best[(i + 1) * width + j] >= best[i * width + j + 1]) i++;
    else j++;
  }
  return pairs;
}

/** The words of a paragraph that are between two places, both included, as a range. */
function within(paragraph: Word[], p: number, from: Place, to: Place): [number, number] {
  if (p < from.p || p > to.p) return [0, 0];
  return [p === from.p ? from.w : 0, p === to.p ? to.w + 1 : paragraph.length];
}

/** Say who speaks from one word to another. Paragraphs are cut where the speaker changes. */
export function setSpeaker(
  paragraphs: Paragraphs,
  from: Place,
  to: Place,
  speaker: number | null,
): Paragraphs {
  const made: Paragraphs = [];
  let cut = false; // whether the last piece ends in the middle of a paragraph, or starts there
  paragraphs.forEach((paragraph, p) => {
    const [start, end] = within(paragraph, p, from, to);
    if (start === end || paragraph[0][4] === speaker) {
      // A piece moved to this speaker joins what they say just after.
      const last = made.at(-1);
      if (cut && last && p === to.p + 1 && last[0][4] === paragraph[0][4])
        made[made.length - 1] = [...last, ...paragraph];
      else made.push(paragraph);
      cut = false;
      return;
    }
    const chosen = paragraph.slice(start, end).map((word) => word.with(4, speaker) as Word);
    const before = paragraph.slice(0, start);
    const after = paragraph.slice(end);
    const partial = before.length > 0 || after.length > 0;
    const last = made.at(-1);
    if (partial && !before.length && last && last[0][4] === speaker)
      made[made.length - 1] = [...last, ...chosen];
    else {
      if (before.length) made.push(before);
      made.push(chosen);
    }
    if (after.length) made.push(after);
    cut = partial && !after.length;
  });
  return made;
}

/** Everything that has no speaker is of this one. */
export function giveRest(paragraphs: Paragraphs, speaker: number): Paragraphs {
  return paragraphs.map((paragraph) =>
    paragraph[0][4] === null ? paragraph.map((word) => word.with(4, speaker) as Word) : paragraph,
  );
}

/** Start a paragraph at a word. */
export function splitAt(paragraphs: Paragraphs, { p, w }: Place): Paragraphs {
  if (!w) return paragraphs;
  return paragraphs.toSpliced(p, 1, paragraphs[p].slice(0, w), paragraphs[p].slice(w));
}

/** Put a paragraph at the end of the one before, whose speaker it takes. */
export function joinBefore(paragraphs: Paragraphs, p: number): Paragraphs {
  if (!p) return paragraphs;
  const before = paragraphs[p - 1];
  const moved = paragraphs[p].map((word) => word.with(4, before[0][4]) as Word);
  return paragraphs.toSpliced(p - 1, 2, [...before, ...moved]);
}

/** Seconds that a paragraph can last before the next sentence starts another. */
export const LENGTHS = [5, 10, 15, 20, 30, 40, 60];
const PAUSE = 2;

/** Divide it all again, as the server does: by speaker, by pauses and by length. */
export function regroup(paragraphs: Paragraphs, seconds: number): Paragraphs {
  const made: Paragraphs = [];
  for (const word of paragraphs.flat()) {
    const block = made.at(-1);
    const last = block?.at(-1);
    const long = block && last && word[0] - block[0][0] > seconds && /[.?!…]$/.test(last[2]);
    if (!block || !last || long || word[4] !== last[4] || word[0] - last[1] > PAUSE)
      made.push([word]);
    else block.push(word);
  }
  return made;
}

/** The length with which it is divided now, or null if it was divided in another way. */
export function lengthOf(paragraphs: Paragraphs): number | null {
  const starts = (list: Paragraphs) => list.map((paragraph) => paragraph.length).join();
  const now = starts(paragraphs);
  // The usual one first: a short transcript is the same with several.
  return [15, ...LENGTHS].find((seconds) => starts(regroup(paragraphs, seconds)) === now) ?? null;
}

/** The words are right: they are no longer doubtful. */
export function confirm(paragraphs: Paragraphs, from: Place, to: Place): Paragraphs {
  return paragraphs.map((paragraph, p) => {
    const [start, end] = within(paragraph, p, from, to);
    if (start === end) return paragraph;
    return paragraph.map((word, w) => (w >= start && w < end ? (word.with(3, 1) as Word) : word));
  });
}
