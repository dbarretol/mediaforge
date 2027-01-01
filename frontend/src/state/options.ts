/** What is chosen in the tools that work on several files. It lasts while the video is open, so
 * that a look at another tool loses nothing. */
import type { CutoutModel, Parts, SpeakModel, SpeechModel, Voice } from '../api';
import type { Faders } from './mixer';
import type { Outline } from './outline';

export const freshOptions = () => ({
  sheet: { more: [] as string[], columns: 5, rows: 4, width: 320, overwrite: false },
  snapshots: {
    more: [] as string[],
    how: 'count' as 'count' | 'every' | 'at',
    count: 10,
    interval: '1:00',
    zipped: false,
    overwrite: false,
  },
  transcribe: {
    more: [] as string[],
    model: 'parakeet' as SpeechModel,
    speakers: 'none' as 'none' | 'count' | 'auto',
    count: 2,
    subtitles: false,
    track: 1,
    outputDir: null as string | null,
    overwrite: false,
  },
  stems: {
    more: [] as string[],
    parts: 'voice' as Parts,
    format: 'wav' as 'wav' | 'flac' | 'm4a',
    track: 1,
    outputDir: null as string | null,
    /** All the parts at once, each with its volume, instead of one alone. */
    mixing: false,
    faders: {} as Faders,
    mixFormat: 'wav' as 'wav' | 'flac' | 'm4a',
  },
  cutout: {
    more: [] as string[],
    model: 'rmbg' as CutoutModel,
    processor: false,
    format: 'png' as 'png' | 'webp',
    /** While what to keep is being drawn. The outlines stay, to change them and try again. */
    drawing: false,
    outlines: [] as Outline[],
    outputDir: null as string | null,
    overwrite: false,
  },
  speak: {
    model: 'piper' as SpeakModel,
    voice: 'man' as Voice,
    /** Seconds between the turns of a conversation. */
    pause: 0.5,
    format: 'wav' as 'wav' | 'm4a',
    listen: false,
    outputDir: null as string | null,
    overwrite: false,
  },
  archive: { more: [] as string[], transcript: false, overwrite: false },
});
