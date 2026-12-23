import { expect, test } from 'vitest';
import { neighbour, withMark } from './marks';
import { channels, median, piecesAt } from './sound';
import { clock, parseClock } from './time';
import { pieces } from './transcript';

test('times are written and read back', () => {
  expect(clock(3723.45)).toBe('1:02:03.450');
  expect(clock(59.9996)).toBe('1:00.000');
  expect(clock(754, 0)).toBe('12:34');
  expect(clock(-1.5, 1)).toBe('-0:01.5');
  for (const seconds of [0, 41.367, 3599.999, 7200]) {
    expect(parseClock(clock(seconds))).toBeCloseTo(seconds, 6);
  }
});

test('what is not a time is refused', () => {
  expect(parseClock('90')).toBe(90);
  expect(parseClock('1:30')).toBe(90);
  for (const text of ['', 'abc', '1:75', '1:60:00', '-5', '1:2:3:4']) {
    expect(parseClock(text)).toBeNull();
  }
});

test('marks stay in order and are not repeated', () => {
  const marks = withMark(withMark([10], 5), 20);
  expect(marks).toEqual([5, 10, 20]);
  expect(withMark(marks, 10.001)).toBe(marks);
  expect(neighbour(marks, 10, true)).toBe(20);
  expect(neighbour(marks, 10, false)).toBe(5);
  expect(neighbour(marks, 20, true)).toBeNull();
});

test('the pieces of sound follow the picture and its offset', () => {
  expect(piecesAt(12, 0, 100)).toEqual([1, 2]);
  expect(piecesAt(12, 5, 100)).toEqual([0, 1]);
  expect(piecesAt(12, -10, 100)).toEqual([2, 3]);
  // Delayed so much that nothing is heard yet: only what is about to start is prepared.
  expect(piecesAt(1, 5, 100)).toEqual([0]);
  expect(piecesAt(1, 30, 100)).toEqual([]);
  expect(piecesAt(95, 0, 100)).toEqual([9]);
  expect(piecesAt(120, 0, 100)).toEqual([]);
});

test('samples are split into two channels', () => {
  const [left, right] = channels(new Int16Array([16384, -32768, 0, 8192]));
  expect([...left]).toEqual([0.5, 0]);
  expect([...right]).toEqual([-1, 0.25]);
});

test('one odd picture does not move the sound', () => {
  expect(median([1.001, 1, 9, 1.002, 0.999])).toBe(1.001);
});

test('a transcript is shown without its marks', () => {
  const found = pieces('# talk\n\n- **File:** a.mp4\n\n**[00:00:01]**\n\n==So== it is 1 = 1.\n');
  expect(found.map((piece) => piece.text).join('')).toBe(
    'File: a.mp4\n\n[00:00:01]\n\nSo it is 1 = 1.\n',
  );
  expect(found.find((piece) => piece.kind === 'doubtful')?.text).toBe('So');
});
