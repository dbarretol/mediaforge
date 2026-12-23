/** Lists of moments, always in order and without repeats. */

/** Closer than this, two moments are the same: less than a picture even at 240 per second. */
const SAME = 0.003;

export function withMark(marks: number[], moment: number): number[] {
  if (marks.some((m) => Math.abs(m - moment) < SAME)) return marks;
  return [...marks, moment].sort((a, b) => a - b);
}

/** The mark after (or before) the moment, or null when there are no more. */
export function neighbour(marks: number[], moment: number, forward: boolean): number | null {
  const found = forward
    ? marks.find((m) => m > moment + SAME)
    : marks.findLast((m) => m < moment - SAME);
  return found ?? null;
}
