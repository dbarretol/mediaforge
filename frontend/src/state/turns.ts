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

/** Who has each voice, when the script has names. */
export type Names = Partial<Record<Voice, string>>;

const NUMBERS = { man: '1', woman: '2' };

/** As it is pasted, or given to the command. */
export const asScript = (turns: Turn[], names: Names): string =>
  turns
    .filter((turn) => turn.text.trim())
    .map(({ voice, text }) => `=== ${names[voice] ?? NUMBERS[voice]} ===\n${text.trim()}`)
    .join('\n\n');

/** Whether someone who already had a voice would get the other one. */
export const isSwapped = (found: Names, known: Names): boolean =>
  (['man', 'woman'] as const).some((voice) => {
    const name = found[voice]?.toLowerCase();
    return name !== undefined && name === known[other(voice)]?.toLowerCase();
  });

export const isBlank = (turns: Turn[]): boolean => turns.every((turn) => !turn.text.trim());
