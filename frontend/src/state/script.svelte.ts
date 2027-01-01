/** A text to read aloud, with one voice or as a conversation. What is typed is kept in the browser,
 * so that reloading loses nothing. */
import { api, type Said, type TextFile } from '../api';
import { isBlank, type Turn, turnOf } from './turns';

const TEXT = 'mediaforge:text:';
const TURNS = 'mediaforge:turns:';

export class Script {
  /** Where it comes from. Without it, it was typed or pasted. */
  readonly file: TextFile | null;
  text = $state('');
  /** Whether it is a conversation. Its turns are apart from the text, and neither changes the other. */
  talking = $state(false);
  turns = $state.raw<Turn[]>([]);
  /** Whether it is not what the file says. The file is never changed. */
  edited = $derived.by(() => this.file !== null && this.text !== this.file.text);

  constructor(file: TextFile | null) {
    this.file = file;
    this.text = this.#stored<string>(TEXT, 'text') ?? file?.text ?? '';
    const turns = this.#stored<Said[]>(TURNS, 'turns') ?? [];
    this.turns = turns.map(({ voice, text }) => turnOf(voice, text));
    this.talking = this.turns.length > 0 && (this.#stored<boolean>(TURNS, 'talking') ?? false);
  }

  write(text: string): void {
    this.text = text;
    this.#store(TEXT, { text });
  }

  /** Leave what was written here, and take again what the file says. */
  restore(): void {
    this.write(this.file?.text ?? '');
  }

  /** What is sent to the server, without what is only for the page. */
  get said(): Said[] {
    return this.turns.map(({ voice, text }) => ({ voice, text }));
  }

  keepTurns(): void {
    if (this.turns.length) this.#store(TURNS, { talking: this.talking, turns: this.said });
  }

  /** The first time, with what was already written: as a script if it is one, or as one turn.
   * It gives who has each voice, or why it is not a script. */
  async converse(): Promise<string> {
    this.talking = true;
    if (this.turns.length && !isBlank(this.turns)) return '';
    this.turns = [turnOf('man', this.text.trim())];
    if (!this.text.trim()) return '';
    try {
      return await this.readTurns(this.text);
    } catch (error) {
      return (error as Error).message;
    }
  }

  async readTurns(text: string): Promise<string> {
    const { turns, speakers } = await api.readScript(text);
    this.turns = turns.map((one) => turnOf(one.voice, one.text));
    return Object.entries(speakers)
      .map(([name, voice]) => `${name} is the ${voice}.`)
      .join(' ');
  }

  #store(kind: string, what: object): void {
    try {
      // With what the file said: if it changes, what was written over the old one is not used.
      const from = this.file?.text ?? '';
      localStorage.setItem(kind + (this.file?.path ?? ''), JSON.stringify({ from, ...what }));
    } catch {
      // Without room or permission to keep it, the page still works.
    }
  }

  #stored<T>(kind: string, name: string): T | null {
    try {
      const kept = JSON.parse(localStorage.getItem(kind + (this.file?.path ?? '')) ?? 'null');
      return kept?.from === (this.file?.text ?? '') ? (kept[name] ?? null) : null;
    } catch {
      return null;
    }
  }
}
