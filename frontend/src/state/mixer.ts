/** The volume of each part of a song while they are mixed, without the page. */

export interface Fader {
  /** Percent: 100 is as in the song. */
  volume: number;
  muted: boolean;
  solo: boolean;
}

export const LOUDEST = 200;
export const freshFader = (): Fader => ({ volume: 100, muted: false, solo: false });
export type Faders = Record<string, Fader>;

/** Which parts are mixed. The music is the sum of the instruments, so it goes only without them. */
export function mixed(names: string[]): string[] {
  const instruments = names.some((name) => name !== 'vocals' && name !== 'instrumental');
  return names.filter((name) => name !== 'instrumental' || !instruments);
}

/** How loud each part is heard, from 0 to 2. With some of them on solo, only those are heard. */
export function volumes(names: string[], faders: Faders): number[] {
  const alone = names.some((name) => faders[name]?.solo);
  return names.map((name) => {
    const { volume, muted, solo } = faders[name] ?? freshFader();
    return (alone ? solo : !muted) ? volume / 100 : 0;
  });
}

/** How much to lower them all, so that raising one does not distort. The result is measured when it
 *  is saved; here, by the waves, the loudest moment stays as loud as with every part at 100. */
export function room(waves: number[][], levels: number[]): number {
  const loudest = (by: (part: number) => number) =>
    Math.max(
      0,
      ...(waves[0] ?? []).map((_, at) =>
        waves.reduce((sum, wave, part) => sum + wave[at] * by(part), 0),
      ),
    );
  const asked = loudest((part) => levels[part] ?? 0);
  return asked > 0 ? Math.min(1, loudest(() => 1) / asked) : 1;
}

/** What is different from the song, to read it before saving: “without voice, guitar at 50%”. */
export function summary(names: string[], levels: number[], label: (name: string) => string) {
  const out = names.filter((_, i) => levels[i] === 0).map(label);
  const changed = names.flatMap((name, i) =>
    levels[i] > 0 && levels[i] !== 1 ? [`${label(name)} at ${Math.round(100 * levels[i])}%`] : [],
  );
  const without = out.length ? [`without ${out.join(', ')}`] : [];
  return [...without, ...changed].join(', ').toLowerCase();
}
