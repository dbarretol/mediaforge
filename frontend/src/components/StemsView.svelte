<script lang="ts">
/** The song and its parts, one under the other, to listen to any of them at a moment. */
import type { Waves } from '../api';
import { app } from '../state/app.svelte';
import { partName, shape } from '../state/waves';
import Icon from './Icon.svelte';

let {
  files,
  waves,
  length,
  playing,
  heard = $bindable(),
}: {
  /** The parts. */
  files: string[];
  /** Null while they are worked out. */
  waves: Waves | null;
  length: number;
  playing: boolean;
  /** Which one is listened to: the song is 0. */
  heard: number;
} = $props();

const names = $derived(['Original', ...files.map(partName)]);
const top = $derived(Math.max(0, ...(waves?.sounds.flat() ?? [])));
const shapes = $derived(waves?.sounds.map((values) => shape(values, top)));

// Those of the list of results.
$effect(() => {
  if (playing) for (const other of document.querySelectorAll('audio')) other.pause();
});

function choose(i: number) {
  if (i === heard && playing) app.player?.pause();
  else {
    heard = i;
    app.player?.play();
  }
}

function jump(i: number, e: MouseEvent & { currentTarget: HTMLElement }) {
  const { left, width } = e.currentTarget.getBoundingClientRect();
  heard = i;
  app.player?.seek((length * (e.clientX - left)) / width);
  app.player?.play();
}
</script>

<div class={['rows', { many: names.length > 3 }]} role="group" aria-label="What you hear">
  {#each names as name, i (name)}
    <div class={['row', { on: i === heard }]}>
      <button type="button" aria-pressed={i === heard} onclick={() => choose(i)}
        title={i === heard && playing ? 'Pause' : `Listen to this one from here`}>
        <Icon name={i === heard && playing ? 'pause' : 'play'} /> {name}</button>
      <!-- svelte-ignore a11y_click_events_have_key_events (the position below and the arrows do it) -->
      <!-- svelte-ignore a11y_no_static_element_interactions -->
      <div class="wave" onclick={(e) => jump(i, e)}>
        {#if waves?.sounds[i] && shapes}
          <svg viewBox="0 0 {waves.sounds[i].length} 2" preserveAspectRatio="none" aria-hidden="true"><path d={shapes[i]} /></svg>
        {:else if i === 0}<span class="muted">Drawing the waves…</span>{/if}
        <span class="cursor" style:left="{(100 * app.moment) / length}%"></span>
      </div>
    </div>
  {/each}
</div>

<style>
  .rows { display: grid; grid-auto-rows: minmax(3rem, var(--wave)); gap: var(--space-2); align-content: center; min-height: 0; overflow-y: auto; }
  .rows.many { grid-auto-rows: minmax(2.25rem, var(--wave-many)); gap: var(--space-1); }
  .row { display: grid; grid-template-columns: var(--names) minmax(0, 1fr); gap: 0; align-items: stretch; }
  button { justify-content: start; min-height: 0; height: 100%; margin-right: var(--space-2); }
  .on button { border-color: var(--accent); background: var(--accent); color: #fff; }
  /* The thumb of the position below is 16 px wide: its middle starts 8 px later. */
  .wave { position: relative; display: grid; align-items: center; margin: 0 8px; border-radius: var(--radius); background: var(--surface); cursor: pointer; }
  .wave .muted { padding: 0 var(--space-3); }
  svg { position: absolute; inset: 0; width: 100%; height: 100%; }
  path { fill: var(--accent-soft); }
  .on path { fill: var(--accent); }
  .cursor { position: absolute; top: 0; bottom: 0; width: 2px; translate: -1px; background: var(--muted); pointer-events: none; }
  .on .cursor { background: var(--danger); }
</style>
