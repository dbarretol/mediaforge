/** The few marks of Markdown that a transcript has, to show it without them. */
export interface Piece {
  text: string;
  kind: 'plain' | 'strong' | 'doubtful';
}

export function pieces(markdown: string): Piece[] {
  // The title is already in the dialog.
  const body = markdown.replace(/^# .*\n+/, '').replace(/^(?:> |- )/gm, '');
  return body
    .split(/(\*\*.+?\*\*|==.+?==)/)
    .filter(Boolean)
    .map((text) => {
      if (/^\*\*.+\*\*$/.test(text)) return { text: text.slice(2, -2), kind: 'strong' };
      if (/^==.+==$/.test(text)) return { text: text.slice(2, -2), kind: 'doubtful' };
      return { text, kind: 'plain' };
    });
}
