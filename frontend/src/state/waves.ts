/** The parts of a song: their names, and how loud each one is along its time. */

const NAMES: Record<string, string> = {
  vocals: 'Voice',
  instrumental: 'Music',
  drums: 'Drums',
  bass: 'Bass',
  guitar: 'Guitar',
  piano: 'Piano',
  other: 'Other',
  rest: 'Other',
};

export const partName = (name: string): string => NAMES[name] ?? name;

/** A closed shape, 2 high and as wide as there are values, the same above and below its middle.
 *  `top` is the value that fills it: the same one for several sounds lets them be compared. */
export function shape(values: number[], top: number): string {
  const heights = values.map((value) => (top > 0 ? Math.max(value / top, 0.01) : 0.01));
  const above = heights.map((h, i) => `${i} ${(1 - h).toFixed(3)}H${i + 1}`);
  const below = heights.map((h, i) => `${i + 1} ${(1 + h).toFixed(3)}H${i}`).reverse();
  return `M${[...above, ...below].join('L')}Z`;
}
