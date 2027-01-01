/** What the page can do with a file, in the order a person looks for it. */
import type { Media, Tool } from '../api';

export interface ToolInfo {
  id: Tool;
  name: string;
  /** What it is for, without knowing the name. */
  goal: string;
}

export const GROUPS: { title: string; tools: ToolInfo[] }[] = [
  {
    title: 'Change it',
    tools: [
      { id: 'mux', name: 'Mux', goal: 'Replace the audio or add a second track, in time with it.' },
      { id: 'split', name: 'Split', goal: 'Cut it into parts, at the moments you mark.' },
    ],
  },
  {
    title: 'Take something from it',
    tools: [
      { id: 'sheet', name: 'Sheet', goal: 'See all of it in one picture.' },
      { id: 'snapshots', name: 'Snapshots', goal: 'Save pictures at full size.' },
      {
        id: 'transcribe',
        name: 'Transcribe',
        goal: 'Turn what is said into text, and correct it.',
      },
      {
        id: 'stems',
        name: 'Separate',
        goal: 'Get the voice of a song and its music, each in a file.',
      },
    ],
  },
  {
    title: 'Save space',
    tools: [
      {
        id: 'archive',
        name: 'Archive',
        goal: 'Keep a summary of a video that takes too much space.',
      },
    ],
  },
];

export const TOOLS = GROUPS.flatMap((group) => group.tools);

/** The only one for pictures, so there is nothing to choose. */
const CUTOUT: ToolInfo = { id: 'cutout', name: 'Cutout', goal: 'Remove the background.' };

/** Those that need no picture. */
const FOR_SOUND: Tool[] = ['transcribe', 'stems'];

/** A recording without picture has fewer, and a picture can only be cut out. */
export const toolsFor = (media: Media | null): ToolInfo[] =>
  media?.still ? [CUTOUT] : TOOLS.filter(({ id }) => media?.picture || FOR_SOUND.includes(id));

/** The tool for a file just opened: the one asked for or, while working, the one in use. */
export function toolAfterOpening(
  media: Media,
  asked: Tool | null | undefined,
  inUse: Tool | null,
): Tool | null {
  if (media.still) return 'cutout';
  const tool = asked === undefined ? inUse : asked;
  return toolsFor(media).some(({ id }) => id === tool) ? tool : null;
}

/** A text has a page of its own, as there is nothing to play yet. */
export const isText = (path: string) => /\.(txt|md|markdown)["\s]*$/i.test(path);

/** “Transcribe 3 files”, or “Transcribe” when there is only one. */
export const several = (verb: string, count: number, things: string) =>
  count > 1 ? `${verb} ${count} ${things}` : verb;
