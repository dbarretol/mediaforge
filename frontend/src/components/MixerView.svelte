<script lang="ts">
/** The parts of a song heard together, each with its volume. */
import type { Waves } from '../api';
import { app } from '../state/app.svelte';
import { type Fader, freshFader, LOUDEST } from '../state/mixer';
import { partName } from '../state/waves';
import Wave from './Wave.svelte';

let {
  names,
  mix,
  levels,
  waves,
  length,
}: {
  /** All the parts there are, in the order of the waves, which start with the song. */
  names: string[];
  /** Those that are mixed, and how loud each one is heard. */
  mix: string[];
  levels: number[];
  /** Null while they are worked out. */
  waves: Waves | null;
  length: number;
} = $props();

const options = app.options.stems;
const top = $derived(Math.max(0, ...(waves?.sounds.flat() ?? [])));
const fader = (name: string) => options.faders[name] ?? freshFader();
const rows = $derived(mix.map((name) => ({ name, label: partName(name), ...fader(name) })));

function change(name: string, what: Partial<Fader>) {
  options.faders = { ...options.faders, [name]: { ...fader(name), ...what } };
}
</script>

<div class="mixer" role="group" aria-label="The volume of each part">
  {#each rows as { name, label, volume, muted, solo }, i (name)}
    <div class={['row', { off: !levels[i] }]}>
      <div class="head">
        <strong>{label}</strong>
        <button type="button" aria-pressed={muted} aria-label="Mute {label}" title="Do not hear this part" onclick={() => change(name, { muted: !muted })}>Mute</button>
        <button type="button" aria-pressed={solo} aria-label="Solo {label}" title="Hear only this part, and the others with Solo" onclick={() => change(name, { solo: !solo })}>Solo</button>
        <input type="range" min="0" max={LOUDEST} step="5" value={volume} aria-label="Volume of {label}" aria-valuetext="{volume}%"
          title="Double-click: 100%" ondblclick={() => change(name, { volume: 100 })}
          oninput={(e) => change(name, { volume: Number(e.currentTarget.value) })} />
        <span class="percent">{volume}%</span>
      </div>
      <Wave values={waves?.sounds[names.indexOf(name) + 1]} {top} {length} on={levels[i] > 0} waiting={i === 0} tall={levels[i] || volume / 100} />
    </div>
  {/each}
</div>

<style>
  .mixer { display: grid; grid-auto-rows: minmax(2.25rem, var(--wave-many)); gap: var(--space-1); align-content: center; min-height: 0; overflow-y: auto; }
  .row { display: grid; grid-template-columns: var(--names) minmax(0, 1fr); align-items: stretch; }
  .head { display: grid; grid-template-columns: 3.5rem auto auto minmax(0, 1fr) 2.75rem; gap: var(--space-2); align-items: center; margin-right: var(--space-2); }
  .off strong, .off .percent { color: var(--muted); }
  button { min-height: 0; height: 1.75rem; padding: 0 var(--space-2); font-size: var(--text-sm); }
  button[aria-pressed="true"] { border-color: var(--accent); background: var(--accent); color: #fff; }
  input { width: 100%; min-width: 0; }
  .percent { font-size: var(--text-sm); text-align: right; font-variant-numeric: tabular-nums; }
</style>
