/** Times as people type them, and as the page shows them. */

/** `1:02:03.450`, without the hours when there are none. */
export function clock(seconds: number, decimals = 3): string {
  const unit = 10 ** decimals;
  const all = Math.round(Math.abs(seconds) * unit);
  const whole = Math.floor(all / unit);
  const hours = Math.floor(whole / 3600);
  const minutes = Math.floor(whole / 60) % 60;
  const two = (n: number) => String(n).padStart(2, '0');
  const rest = decimals ? `.${String(all % unit).padStart(decimals, '0')}` : '';
  const start = hours ? `${hours}:${two(minutes)}` : `${minutes}`;
  return `${seconds < 0 && all ? '-' : ''}${start}:${two(whole % 60)}${rest}`;
}

/** Seconds in `90`, `1:30` or `1:02:03.5`, or null when it is not a time. */
export function parseClock(text: string): number | null {
  const match = /^(?:(?:(\d+):)?(\d+):)?(\d+(?:\.\d+)?)$/.exec(text.trim());
  if (!match) return null;
  const [, hours, minutes, seconds] = match;
  if (minutes !== undefined && Number(seconds) >= 60) return null;
  if (hours !== undefined && Number(minutes) >= 60) return null;
  return Number(hours ?? 0) * 3600 + Number(minutes ?? 0) * 60 + Number(seconds);
}

export function fileSize(bytes: number): string {
  if (bytes < 1e6) return `${Math.ceil(bytes / 1e3)} KB`;
  return bytes < 1e9 ? `${(bytes / 1e6).toFixed(0)} MB` : `${(bytes / 1e9).toFixed(2)} GB`;
}
