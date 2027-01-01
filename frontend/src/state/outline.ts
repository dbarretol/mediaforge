/** What is drawn around a subject by hand: points from 0 to 1 of the picture, without the page. */

export type Point = [number, number];
export type Outline = Point[];

/** Closer points say nothing new. */
const STEP = 0.004;
const SMALLEST = 0.02;

const within = (n: number) => Math.min(1, Math.max(0, n));

/** Going out of the picture draws along its border, so that a subject cut by it is easy. */
export function withPoint(outline: Outline, x: number, y: number): Outline {
  const point: Point = [within(x), within(y)];
  const last = outline.at(-1);
  if (last && Math.hypot(point[0] - last[0], point[1] - last[1]) < STEP) return outline;
  return [...outline, point];
}

/** Whether it goes around something, and is not a click or a slip of the hand. */
export function isUseful(outline: Outline): boolean {
  if (outline.length < 3) return false;
  return [0, 1].every((axis) => {
    const all = outline.map((point) => point[axis]);
    return Math.max(...all) - Math.min(...all) >= SMALLEST;
  });
}

/** For an SVG whose view is 1 by 1. */
export const toPath = (outline: Outline) =>
  outline.length ? `M${outline.map((point) => point.join(' ')).join('L')}Z` : '';
