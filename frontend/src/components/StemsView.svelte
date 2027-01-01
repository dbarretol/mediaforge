<script lang="ts">
/** The song and its parts, one under the other, to listen to any of them at a moment. */
import type { Waves } from '../api';
import { app } from '../state/app.svelte';
import { partName } from '../state/waves';
import Icon from './Icon.svelte';
import Wave from './Wave.svelte';

let {
  names: parts,
  waves,
  length,
  playing,
  heard = $bindable(),
}: {
  /** What each part is. */
  names: string[];
  /** Null while they are worked out. */
  waves: Waves | null;
  length: number;
  playing: boolean;
  /** Which one is listened to: the song is 0. */
  heard: number;
} = $props();

const names = $derived(['Original', ...parts.map(partName)]);
const top = $derived(Math.max(0, ...(waves?.sounds.flat() ?? [])));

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
</script>

<div class={['rows', { many: names.length > 3 }]} role="group" aria-label="What you hear">
  {#each names as name, i (name)}
    <div class={['row', { on: i === heard }]}>
      <button type="button" aria-pressed={i === heard} onclick={() => choose(i)}
        title={i === heard && playing ? 'Pause' : `Listen to this one from here`}>
        <Icon name={i === heard && playing ? 'pause' : 'play'} /> {name}</button>
      <Wave values={waves?.sounds[i]} {top} {length} on={i === heard} waiting={i === 0} onJump={() => (heard = i)} />
    </div>
  {/each}
</div>

<style>
  .rows { display: grid; grid-auto-rows: minmax(3rem, var(--wave)); gap: var(--space-2); align-content: center; min-height: 0; overflow-y: auto; }
  .rows.many { grid-auto-rows: minmax(2.25rem, var(--wave-many)); gap: var(--space-1); }
  .row { display: grid; grid-template-columns: var(--names) minmax(0, 1fr); gap: 0; align-items: stretch; }
  button { justify-content: start; min-height: 0; height: 100%; margin-right: var(--space-2); }
  .on button { border-color: var(--accent); background: var(--accent); color: #fff; }
</style>
