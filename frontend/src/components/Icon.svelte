<script lang="ts" module>
/** Line icons on a 24 px grid, drawn for this app (stroke = currentColor). */
const PATHS = {
  check: 'm5.5 12.5 4.500 4.500 8.500-10',
  close: 'm6.5 6.5 11 11m0-11-11 11',
  down: 'M12 5v14M6 13l6 6 6-6',
  folder:
    'M3 7.5V18a1.5 1.5 0 0 0 1.5 1.5h15A1.5 1.5 0 0 0 21 18v-8.5A1.5 1.5 0 0 0 19.5 8H12l-2-2.5H4.500A1.5 1.5 0 0 0 3 7Z',
  info: 'M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17ZM12 11v5.5M12 7.750v.01',
  keyboard: 'M3.5 6.5h17v11h-17zM7 10h.01M10 10h.01M13 10h.01M16 10h.01M8 14h8',
  mark: 'M12 3.5v17M8 3.5h8M8 20.500h8',
  next: 'M7 6v12l8-6zM17.5 6v12',
  pause: 'M8.5 5.500v13M15.500 5.500v13',
  pencil: 'M4.5 19.5l1-4.5L16 4.500l3.500 3.500L9 18.500l-4.500 1ZM13.500 7l3.500 3.500',
  play: 'M8 5v14l11-7Z',
  prev: 'M17 6v12l-8-6zM6.500 6v12',
  redo: 'm15 14 5-5-5-5M20 9H9.5a5.5 5.5 0 0 0 0 11H13',
  trash: 'M5 7h14M10 7V4.5h4V7M7 7l1 12.5h8L17 7',
  up: 'M12 19V5M6 11l6-6 6 6',
  undo: 'M9 14 4 9l5-5M4 9h10.5a5.5 5.5 0 0 1 0 11H11',
} as const;

export type IconName = keyof typeof PATHS;
</script>

<script lang="ts">
let { name, size = 18 }: { name: IconName; size?: number } = $props();
</script>

<!-- Decorative: the button or text next to it carries the name. -->
<svg
  width={size}
  height={size}
  viewBox="0 0 24 24"
  fill="none"
  stroke="currentColor"
  stroke-width="1.75"
  stroke-linecap="round"
  stroke-linejoin="round"
  aria-hidden="true"
  focusable="false"
>
  <path d={PATHS[name]} />
</svg>

<style>
  svg { flex: none; display: block; }
</style>
