<script lang="ts">
/** A picture and its cutout, one beside the other or in the same place with a line between them.
 * The cutout can be seen on several backgrounds. */
import { baseName, cutoutUrl, type Media, stillUrl } from '../api';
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
let how = $state<'slider' | 'sides'>('slider');
/** Where the line is, from 0 to 100: the original is on its left. */
let line = $state(50);

const own = $derived(app.jobs.filter((j) => j.tool === 'cutout' && j.source === media.path));
const last = $derived(own.at(-1));
/** One for each file: a cutout that was replaced is no longer there. */
const made = $derived(
  own.filter(
    (j, i) =>
      j.state === 'done' && !own.slice(i + 1).some((later) => later.outputs[0] === j.outputs[0]),
  ),
);
/** The one chosen, until there is a newer one. */
let chosen = $state.raw<{ id: number; newest: number } | null>(null);
const newest = $derived(made.at(-1));
const result = $derived(
  (chosen?.newest === newest?.id && made.find((j) => j.id === chosen?.id)) || newest,
);
const plain = $derived({ checkers: '', white: '#ffffff', dark: '#15191b', colour }[behind]);
const shape = $derived(media.picture ? media.picture.width / media.picture.height : 1);
</script>

<div class="view">
  {#if result && how === 'slider'}
    <figure class="both">
      <figcaption><span>Original</span><span>Cutout {@render full(result.id)}</span></figcaption>
      <div class="frame">
        <div class="stack" style:--shape={shape} style:--line="{line}%">
          <img class={['new', { checkers: !plain }]} style:background={plain || null} src={cutoutUrl(result.id)} alt="Without its background" />
          <img class="old checkers" src={stillUrl(media.path)} alt="Original" />
          <input type="range" min="0" max="100" step="0.1" bind:value={line} aria-label="How much of the original is seen"
            aria-valuetext="{Math.round(line)}% original" />
          <span class="line" aria-hidden="true"></span>
        </div>
      </div>
    </figure>
  {:else}
    <figure>
      <figcaption>Original</figcaption>
      <div class="frame"><img class="checkers" src={stillUrl(media.path)} alt="Original" /></div>
    </figure>
    <figure>
      <figcaption>Cutout {#if result}{@render full(result.id)}{/if}</figcaption>
      <div class="frame">
        {#if result}
          <img class={{ checkers: !plain }} style:background={plain || null} src={cutoutUrl(result.id)} alt="Without its background" />
        {:else}
          <p class="muted">{last?.state === 'working' ? last.stage || 'Working' : last?.state === 'waiting' ? 'Waiting' : 'The cutout appears here.'}</p>
        {/if}
      </div>
    </figure>
  {/if}
  {#if result}
    <div class="controls">
      {#if made.length > 1}
        <label class="check which"><strong>Cutout</strong>
          <select value={result.id} onchange={(e) => (chosen = { id: Number(e.currentTarget.value), newest: newest?.id ?? 0 })}>
            {#each made as { id, outputs } (id)}<option value={id}>{baseName(outputs[0])}</option>{/each}
          </select></label>
      {/if}
      <fieldset>
        <legend>Compare</legend>
        <label class="check"><input type="radio" name="how" value="slider" bind:group={how} />With a slider</label>
        <label class="check"><input type="radio" name="how" value="sides" bind:group={how} />Side by side</label>
      </fieldset>
      <fieldset>
        <legend>See it on</legend>
        {#each BACKGROUNDS as { id, name } (id)}
          <label class="check"><input type="radio" name="behind" value={id} bind:group={behind} />{name}</label>
        {/each}
        <input type="color" bind:value={colour} oninput={() => (behind = 'colour')} aria-label="Colour behind the cutout" />
        <span class="hint">Only to look: the file stays transparent.</span>
      </fieldset>
    </div>
  {/if}
</div>

{#snippet full(id: number)}<a href={cutoutUrl(id)} target="_blank">Full size</a>{/snippet}

<style>
  .view { display: grid; grid-template: minmax(0, 1fr) auto / repeat(2, minmax(0, 1fr)); gap: var(--space-3); min-height: 0; padding: var(--space-4); background: var(--canvas); }
  figure { display: grid; grid-template-rows: auto minmax(0, 1fr); gap: var(--space-2); min-height: 0; margin: 0; }
  .both, .controls { grid-column: 1 / -1; }
  figcaption { display: flex; justify-content: space-between; font-size: var(--text-sm); font-weight: 600; }
  a { margin-left: var(--space-2); color: var(--accent-strong); }
  .frame { display: grid; place-items: center; min-height: 0; }
  .frame > img { display: block; max-width: 100%; max-height: 100%; min-height: 0; box-shadow: var(--paper-shadow); }

  /* As big as it fits, so that a small picture can be looked at closely too. */
  .both .frame { container-type: size; }
  .stack { position: relative; width: min(100cqw, 100cqh * var(--shape)); aspect-ratio: var(--shape); box-shadow: var(--paper-shadow); }
  .stack img, .stack input { position: absolute; inset: 0; width: 100%; height: 100%; }
  .old { clip-path: inset(0 calc(100% - var(--line)) 0 0); }
  .new { clip-path: inset(0 0 0 var(--line)); }
  /* It covers the picture, so that it can be dragged from anywhere and moved with the arrows. */
  .stack input { margin: 0; opacity: 0; appearance: none; cursor: ew-resize; touch-action: pan-y; }
  .stack input::-webkit-slider-thumb { appearance: none; width: 2px; height: 100%; }
  .stack input::-moz-range-thumb { width: 2px; border: 0; }
  .line { position: absolute; top: 0; bottom: 0; left: var(--line); width: 2px; margin-left: -1px; background: #fff; box-shadow: 0 0 0 1px rgb(30 43 47 / 0.45); pointer-events: none; }
  .line::after { content: '‹ ›'; position: absolute; top: 50%; left: 50%; display: grid; place-items: center; width: 2rem; height: 2rem; border-radius: 50%; background: #fff; color: var(--ink); font-weight: 700; box-shadow: 0 0 0 1px rgb(30 43 47 / 0.45), var(--paper-shadow); translate: -50% -50%; }
  .stack input:focus-visible + .line::after { outline: 3px solid var(--accent); outline-offset: 2px; }

  .controls { display: flex; flex-wrap: wrap; gap: var(--space-2) 2.5rem; }
  fieldset { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2) var(--space-4); }
  .which { align-items: center; flex-basis: 100%; }
  .which select { min-width: 0; }
  legend { float: left; margin: 0; }
  input[type="color"] { width: 2.5rem; height: var(--control-h); padding: 2px; border: 1px solid var(--line); border-radius: var(--radius); background: var(--surface); }
</style>
