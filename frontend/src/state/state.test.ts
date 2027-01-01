import { expect, test, vi } from 'vitest';
import type { Media, Word } from '../api';
import { neighbour, withMark } from './marks';
import { freshFader, mixed, room, summary, volumes } from './mixer';
import { isUseful, type Outline, toPath, withPoint } from './outline';
import { channels, median, OffsetSound, piecesAt } from './sound';
import { clock, parseClock } from './time';
import { isText, toolAfterOpening, toolsFor } from './tools';
import {
  confirm,
  giveRest,
  joinBefore,
  lengthOf,
  placeAt,
  regroup,
  retext,
  setSpeaker,
  splitAt,
} from './transcript';
import { addAfter, asScript, isBlank, isSwapped, move, swap, turnOf } from './turns';
import { partName, shape } from './waves';

test('the music is mixed only when its instruments are not there', () => {
  const all = ['vocals', 'instrumental', 'drums', 'bass'];
  expect(mixed(all)).toEqual(['vocals', 'drums', 'bass']);
  expect(mixed(['vocals', 'instrumental'])).toEqual(['vocals', 'instrumental']);
  expect(mixed(['rest', 'drums'])).toEqual(['rest', 'drums']);
});

test('each part of a mix has its volume, and solo leaves the others out', () => {
  const names = ['vocals', 'drums', 'bass'];
  const fader = (change: object) => ({ ...freshFader(), ...change });
  expect(volumes(names, {})).toEqual([1, 1, 1]);
  const faders = { vocals: fader({ muted: true }), bass: fader({ volume: 50 }) };
  expect(volumes(names, faders)).toEqual([0, 1, 0.5]);
  expect(volumes(names, { ...faders, bass: fader({ volume: 50, solo: true }) })).toEqual([
    0, 0, 0.5,
  ]);
  // One that another result had does not count.
  expect(volumes(names, { piano: fader({ solo: true }) })).toEqual([1, 1, 1]);
  expect(summary(names, [0, 1, 0.5], partName)).toBe('without voice, bass at 50%');
  expect(summary(names, [1, 1, 1], partName)).toBe('');
});

test('raising a part lowers them all, and lowering it does not', () => {
  const waves = [
    [0.5, 0.1],
    [0.3, 0.1],
  ];
  expect(room(waves, [1, 1])).toBe(1);
  expect(room(waves, [1, 0])).toBe(1);
  expect(room(waves, [2, 1])).toBeCloseTo(0.8 / 1.3);
  expect(room(waves, [0, 0])).toBe(1);
  expect(room([], [])).toBe(1);
});

test('a wave fills its height with the loudest value, and silence is still a line', () => {
  expect(shape([0.5, 0], 0.5)).toBe('M0 0.000H1L1 0.990H2L2 1.010H1L1 2.000H0Z');
  expect(shape([0], 0)).toBe('M0 0.990H1L1 1.010H0Z');
});

test('a sound can be changed or moved while it is still being read', async () => {
  // As in a browser, where stopping what has not started is an error.
  const nodes: { at: number; stopped: boolean }[] = [];
  const context = {
    currentTime: 1,
    getOutputTimestamp: () => ({ contextTime: 1, performanceTime: 1000 }),
    createGain: () => ({ gain: { value: 1 }, connect() {}, disconnect() {} }),
    createBuffer: () => ({ duration: 10, getChannelData: () => new Float32Array(2) }),
    createBufferSource() {
      const node = {
        at: -1,
        stopped: false,
        connect() {},
        start(at: number) {
          node.at = at;
        },
        stop() {
          if (node.at < 0) throw new Error('InvalidStateError');
          node.stopped = true;
        },
      };
      nodes.push(node);
      return node;
    },
  } as unknown as AudioContext;
  const answers: (() => void)[] = [];
  const answer = { ok: true, arrayBuffer: async () => new Int16Array(4).buffer };
  vi.stubGlobal('fetch', () => new Promise((done) => answers.push(() => done(answer))));

  const sound = new OffsetSound(context, {} as AudioNode);
  sound.source = { tracks: [{ path: 'voice', stream: 0 }], duration: 5, offset: 0 };
  sound.follow({ moment: 0, at: 1000 });
  const tracks = ['drums', 'bass'].map((path) => ({ path, stream: 0 }));
  sound.source = { tracks, duration: 5, offset: 0 };
  sound.follow({ moment: 0, at: 1000 });
  const [voice, drums, bass] = answers;
  voice();
  drums();
  await new Promise((done) => setTimeout(done, 5));
  expect(nodes).toEqual([]); // several tracks wait for each other
  bass();
  await vi.waitFor(() => expect(nodes.length).toBe(2));
  expect(nodes[0].at).toBe(nodes[1].at);
  sound.stop();
  expect(nodes.every((node) => node.stopped)).toBe(true);
  vi.unstubAllGlobals();
});

test('a conversation is written as a script, and keeps who has each voice', () => {
  const turns = [turnOf('woman', ' Hola: sí. '), turnOf('man', ' '), turnOf('man', 'Vale')];
  expect(asScript(turns, {})).toBe('=== 2 ===\nHola: sí.\n\n=== 1 ===\nVale');
  expect(asScript(turns, { woman: 'Ana' })).toBe('=== Ana ===\nHola: sí.\n\n=== 1 ===\nVale');
  // The first one to speak is taken for the man, unless it is known that she is not.
  expect(isSwapped({ man: 'ANA', woman: 'Luis' }, { man: 'Luis', woman: 'Ana' })).toBe(true);
  expect(isSwapped({ man: 'Ana' }, { woman: 'Ana' })).toBe(true);
  expect(isSwapped({ man: 'Luis', woman: 'Eva' }, { man: 'Luis', woman: 'Ana' })).toBe(false);
  expect(isSwapped({}, {})).toBe(false);
});

test('the turns of a conversation alternate, move and swap their voices', () => {
  const one = [turnOf('man', 'Hola')];
  const three = addAfter(addAfter(one, 0), 1);
  expect(three.map((turn) => turn.voice)).toEqual(['man', 'woman', 'man']);
  expect(new Set(three.map((turn) => turn.id)).size).toBe(3);
  expect(addAfter([], -1)[0].voice).toBe('man');
  expect(move(three, 0, 1).map((turn) => turn.text)).toEqual(['', 'Hola', '']);
  expect(move(three, 0, -1)).toBe(three);
  expect(move(three, 2, 1)).toBe(three);
  expect(swap(three).map((turn) => turn.voice)).toEqual(['woman', 'man', 'woman']);
  expect(isBlank(three)).toBe(false);
  expect(isBlank([turnOf('man', '  ')])).toBe(true);
});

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

const talk: Word[][] = [
  [
    [0, 1, 'So', 0.9, 1],
    [1, 2, 'Nour', 0.2, 1],
    [2, 3, 'agrees.', 0.9, 1],
  ],
  [
    [5, 6, 'Yes,', 0.9, 2],
    [6, 7, 'I', 0.9, 2],
    [7, 8, 'do.', 0.9, 2],
  ],
];
const texts = (paragraphs: Word[][]) => paragraphs.map((p) => p.map((w) => w[2]).join(' '));

test('a corrected word keeps the time of the one it replaces', () => {
  const [first, second] = retext(talk, 0, 'So Noor agrees.');
  expect(first).toEqual([talk[0][0], [1, 2, 'Noor', 1, 1], talk[0][2]]);
  expect(second).toBe(talk[1]);
  expect(retext(talk, 0, ' So  Nour agrees. ')).toBe(talk);
});

test('added words share the time of what they replace, or of the pause', () => {
  expect(retext(talk, 0, 'So No or agrees.')[0].slice(1, 3)).toEqual([
    [1, 1.5, 'No', 1, 1],
    [1.5, 2, 'or', 1, 1],
  ]);
  expect(retext(talk, 0, 'So Nour now agrees.')[0][2]).toEqual([2, 2, 'now', 1, 1]);
  expect(retext(talk, 0, 'Well So Nour agrees. Right')[0].map((w) => w[0])).toEqual([
    0, 0, 1, 2, 3,
  ]);
});

test('a new line makes a paragraph, and an empty text removes it', () => {
  expect(texts(retext(talk, 1, 'Yes,\n\nI do.'))).toEqual(['So Nour agrees.', 'Yes,', 'I do.']);
  expect(texts(retext(talk, 0, '  '))).toEqual(['Yes, I do.']);
});

test('what is chosen goes to another speaker, and joins what they say next to it', () => {
  const moved = setSpeaker(talk, { p: 0, w: 2 }, { p: 0, w: 2 }, 2);
  expect(texts(moved)).toEqual(['So Nour', 'agrees. Yes, I do.']);
  expect(moved[1].every((w) => w[4] === 2)).toBe(true);
  expect(texts(setSpeaker(talk, { p: 1, w: 1 }, { p: 1, w: 1 }, 3))).toEqual([
    'So Nour agrees.',
    'Yes,',
    'I',
    'do.',
  ]);
  // Whole paragraphs stay apart: they were for a reason, such as a pause.
  expect(texts(setSpeaker(talk, { p: 1, w: 0 }, { p: 1, w: 2 }, 1))).toEqual(texts(talk));
  expect(texts(setSpeaker(talk, { p: 0, w: 1 }, { p: 1, w: 0 }, 3))).toEqual([
    'So',
    'Nour agrees. Yes,',
    'I do.',
  ]);
});

test('words that were checked are no longer doubtful', () => {
  const checked = confirm(talk, { p: 0, w: 0 }, { p: 0, w: 1 });
  expect(checked[0].map((w) => w[3])).toEqual([1, 1, 0.9]);
});

test('the word that is heard is found', () => {
  expect(placeAt(talk, 1.5)).toEqual({ p: 0, w: 1 });
  expect(placeAt(talk, 4.97)).toEqual({ p: 1, w: 0 }); // the picture shown after going to 5
  expect(placeAt(talk, 4)).toEqual({ p: 0, w: 2 });
  expect(placeAt(talk, 99)).toEqual({ p: 1, w: 2 });
  expect(placeAt([[[3, 4, 'late', 1, null]]], 1)).toBeNull();
});

test('paragraphs are split, joined, and given to who has none', () => {
  const split = splitAt(talk, { p: 1, w: 1 });
  expect(texts(split)).toEqual(['So Nour agrees.', 'Yes,', 'I do.']);
  expect(texts(joinBefore(split, 2))).toEqual(texts(talk));
  expect(joinBefore(talk, 1)[0].every((w) => w[4] === 1)).toBe(true);
  expect(splitAt(talk, { p: 1, w: 0 })).toBe(talk);
  const free = setSpeaker(talk, { p: 1, w: 0 }, { p: 1, w: 2 }, null);
  expect(giveRest(free, 5).map((p) => p[0][4])).toEqual([1, 5]);
});

test('the length of the paragraphs can be changed, and is known afterwards', () => {
  const long: Word[] = Array.from({ length: 60 }, (_, i) => [
    i,
    i + 1,
    i % 3 ? 'a' : 'b.',
    1,
    null,
  ]);
  for (const seconds of [5, 20]) {
    const made = regroup([long], seconds);
    expect(made.flat()).toEqual(long);
    expect(made.slice(0, -1).every((p) => p.at(-1)?.[2] === 'b.')).toBe(true);
    expect(lengthOf(made)).toBe(seconds);
  }
  expect(regroup([long], 5).length).toBeGreaterThan(regroup([long], 20).length);
  expect(lengthOf(splitAt([long], { p: 0, w: 2 }))).toBeNull();
  // Neither a pause nor a change of speaker is ever joined.
  expect(texts(regroup(talk, 60))).toEqual(texts(talk));
});

const media = (picture: Media['picture']): Media => ({
  path: 'a.mkv',
  name: 'a.mkv',
  folder: '',
  size: 1,
  duration: 1,
  still: false,
  picture,
  sounds: [],
});
const film = media({ codec: 'h264', width: 1, height: 1, rate: 25 });

test('a recording without picture can be transcribed or separated', () => {
  expect(toolsFor(film)).toHaveLength(7);
  expect(toolsFor(media(null)).map((t) => t.id)).toEqual(['transcribe', 'stems']);
  expect(toolAfterOpening(media(null), 'split', null)).toBeNull();
  expect(toolAfterOpening(media(null), undefined, 'stems')).toBe('stems');
});

test('a picture can only be cut out, and nothing else can', () => {
  const photo = { ...film, still: true };
  expect(toolsFor(photo).map((t) => t.id)).toEqual(['cutout']);
  expect(toolAfterOpening(photo, 'split', null)).toBe('cutout');
  expect(toolAfterOpening(film, undefined, 'cutout')).toBeNull();
});

test('another video goes on with the tool in use, unless one is asked for', () => {
  expect(toolAfterOpening(film, undefined, null)).toBeNull();
  expect(toolAfterOpening(film, undefined, 'split')).toBe('split');
  expect(toolAfterOpening(film, null, 'split')).toBeNull();
  expect(toolAfterOpening(film, 'mux', 'split')).toBe('mux');
});

test('a text is known by its name, also as Explorer copies it', () => {
  for (const path of ['C:\\a\\notes.txt', 'notes.MD', '"C:\\a b\\notes.markdown"'])
    expect(isText(path)).toBe(true);
  for (const path of ['talk.mp4', 'notes.txt.mp4', 'txt', 'C:\\notes.txt\\talk.mkv'])
    expect(isText(path)).toBe(false);
});

test('an outline follows the border, and a click is not one', () => {
  const draw = (...points: [number, number][]) =>
    points.reduce<Outline>((outline, [x, y]) => withPoint(outline, x, y), []);
  expect(draw([0.5, 0.5], [0.501, 0.5], [1.3, -0.2])).toEqual([
    [0.5, 0.5],
    [1, 0],
  ]);
  expect(isUseful(draw([0.1, 0.1], [0.4, 0.1], [0.4, 0.5]))).toBe(true);
  expect(isUseful(draw([0.1, 0.1], [0.4, 0.1], [0.7, 0.1]))).toBe(false);
  expect(isUseful(draw([0.1, 0.1]))).toBe(false);
  expect(toPath(draw([0, 0], [1, 0], [1, 1]))).toBe('M0 0L1 0L1 1Z');
  expect(toPath([])).toBe('');
});
