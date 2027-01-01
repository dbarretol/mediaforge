/** The turns of a conversation, without the page. */
import type { Voice } from '../api';

export interface Turn {
  /** Only for the page, to tell one from another while they move. */
  id: number;
  voice: Voice;
  text: string;
}

let last = 0;

export const other = (voice: Voice): Voice => (voice === 'man' ? 'woman' : 'man');

export const turnOf = (voice: Voice, text = ''): Turn => ({ id: ++last, voice, text });

/** With a new one after `at`, said by the other voice. */
export function addAfter(turns: Turn[], at: number): Turn[] {
  const before = turns[at];
  return turns.toSpliced(at + 1, 0, turnOf(before ? other(before.voice) : 'man'));
}

export function move(turns: Turn[], at: number, by: -1 | 1): Turn[] {
  const to = at + by;
  if (to < 0 || to >= turns.length) return turns;
  return turns.with(at, turns[to]).with(to, turns[at]);
}

export const swap = (turns: Turn[]): Turn[] =>
  turns.map((turn) => ({ ...turn, voice: other(turn.voice) }));

export const isBlank = (turns: Turn[]): boolean => turns.every((turn) => !turn.text.trim());
