<script lang="ts">
/** A picture beside its cutout, which can be seen on several backgrounds. */
import { cutoutUrl, type Media, stillUrl } from '../api';
import { app } from '../state/app.svelte';

let { media }: { media: Media } = $props();

const BACKGROUNDS = [
  { id: 'checkers', name: 'Transparent' },
  { id: 'white', name: 'White' },
  { id: 'dark', name: 'Dark' },
  { id: 'colour', name: 'Colour' },
] as const;

let behind = $state<(typeof BACKGROUNDS)[number]['id']>('checkers');
let colour = $state('#2f9e5b');

const own = $derived(app.jobs.filter((j) => j.tool === 'cutout' && j.source === media.path));
const last = $derived(own.at(-1));
const result = $derived(own.findLast((j) => j.state === 'done'));
const plain = $derived({ checkers: '', white: '#ffffff', dark: '#15191b', colour }[behind]);
</script>

<div class="view">
  <figure>
    <figcaption>Original</figcaption>
    <div class="frame"><img class="checkers" src={stillUrl(media.path)} alt="Original" /></div>
  </figure>
  <figure>
    <figcaption>Cutout
      {#if result}<a href={cutoutUrl(result.id)} target="_blank">Full size</a>{/if}
    </figcaption>
    <div class="frame">
      {#if result}
        <img class={{ checkers: !plain }} style:background={plain || null} src={cutoutUrl(result.id)} alt="Without its background" />
      {:else}
        <p class="muted">{last?.state === 'working' ? last.stage || 'Working' : last?.state === 'waiting' ? 'Waiting' : 'The cutout appears here.'}</p>
      {/if}
    </div>
  </figure>
  {#if result}
    <fieldset>
      <legend>See it on</legend>
      {#each BACKGROUNDS as { id, name } (id)}
        <label class="check"><input type="radio" name="behind" value={id} bind:group={behind} />{name}</label>
      {/each}
      <input type="color" bind:value={colour} oninput={() => (behind = 'colour')} aria-label="Colour behind the cutout" />
      <span class="hint">Only to look: the file stays transparent.</span>
    </fieldset>
  {/if}
</div>

<style>
  .view { display: grid; grid-template: minmax(0, 1fr) auto / repeat(2, minmax(0, 1fr)); gap: var(--space-3); min-height: 0; padding: var(--space-4); background: var(--canvas); }
  figure { display: grid; grid-template-rows: auto minmax(0, 1fr); gap: var(--space-2); min-height: 0; margin: 0; }
  figcaption { display: flex; justify-content: space-between; font-size: var(--text-sm); font-weight: 600; }
  a { color: var(--accent-strong); }
  .frame { display: grid; place-items: center; min-height: 0; }
  img { display: block; max-width: 100%; max-height: 100%; min-height: 0; box-shadow: var(--paper-shadow); }
  fieldset { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2) var(--space-4); grid-column: 1 / -1; }
  legend { float: left; margin: 0; }
  input[type="color"] { width: 2.5rem; height: var(--control-h); padding: 2px; border: 1px solid var(--line); border-radius: var(--radius); background: var(--surface); }
</style>
