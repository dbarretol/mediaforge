/** A text to read aloud. What is typed is kept in the browser, so that reloading loses nothing. */
import type { TextFile } from '../api';

const STORED = 'mediaforge:text:';

export class Script {
  /** Where it comes from. Without it, it was typed or pasted. */
  readonly file: TextFile | null;
  text = $state('');
  /** Whether it is not what the file says. The file is never changed. */
  edited = $derived.by(() => this.file !== null && this.text !== this.file.text);

  constructor(file: TextFile | null) {
    this.file = file;
    this.text = this.#stored() ?? file?.text ?? '';
  }

  write(text: string): void {
    this.text = text;
    try {
      // With what the file said: if it changes, what was written over the old one is not used.
      localStorage.setItem(this.#key, JSON.stringify({ from: this.file?.text ?? '', text }));
    } catch {
      // Without room or permission to keep it, the page still works.
    }
  }

  /** Leave what was written here, and take again what the file says. */
  restore(): void {
    this.write(this.file?.text ?? '');
  }

  get #key(): string {
    return STORED + (this.file?.path ?? '');
  }

  #stored(): string | null {
    try {
      const kept = JSON.parse(localStorage.getItem(this.#key) ?? 'null');
      return kept?.from === (this.file?.text ?? '') ? kept.text : null;
    } catch {
      return null;
    }
  }
}
