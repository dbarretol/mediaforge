<script lang="ts">
/** A picture and its cutout, one beside the other or in the same place with a line between them.
 * The cutout can be seen on several backgrounds. */
import { baseName, cutoutUrl, type Media, stillUrl } from '../api';
import { app } from '../state/app.svelte';
import { isUseful, type Outline, toPath, withPoint } from '../state/outline';
import Icon from './Icon.svelte';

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

const options = app.options.cutout;
/** The one that the hand is drawing. */
let current = $state.raw<Outline | null>(null);
const outlines = $derived(current ? [...options.outlines, current] : options.outlines);

function draw(e: PointerEvent, first = false) {
  if (first) {
    if (e.button) return;
    (e.currentTarget as Element).setPointerCapture(e.pointerId);
    current = [];
  }
  if (!current) return;
  const { left, top, width, height } = (e.currentTarget as Element).getBoundingClientRect();
  current = withPoint(current, (e.clientX - left) / width, (e.clientY - top) / height);
}
function lift() {
  if (current && isUseful(current)) options.outlines = [...options.outlines, current];
  current = null;
}
const undo = () => {
  options.outlines = options.outlines.slice(0, -1);
};
function onkeydown(e: KeyboardEvent) {
  if (!options.drawing || document.querySelector('dialog[open]')) return;
  if (e.key === 'Escape') options.drawing = false;
  if ((e.ctrlKey || e.metaKey) && !e.shiftKey && e.key.toLowerCase() === 'z') undo();
}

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

<svelte:window {onkeydown} />

<div class="view">
  {#if options.drawing}
    <figure class="both">
      <figcaption>Draw around what you want to keep, with a little room around it. The rest goes.</figcaption>
      <div class="frame">
        <div class="stack" style:--shape={shape}>
          <img class="checkers" src={stillUrl(media.path)} alt="Original" />
          <svg viewBox="0 0 1 1" preserveAspectRatio="none" role="img" aria-label="{outlines.length} drawn"
            onpointerdown={(e) => draw(e, true)} onpointermove={(e) => draw(e)} onpointerup={lift} onpointercancel={() => (current = null)}>
            <!-- A subject cut by the border is easier to draw from a little further out. -->
            <rect class="reach" x="-0.06" y="-0.06" width="1.12" height="1.12" />
            <mask id="outside" maskUnits="userSpaceOnUse" x="0" y="0" width="1" height="1">
              <rect width="1" height="1" fill="#fff" />
              {#each outlines as outline, i (i)}<path d={toPath(outline)} fill="#000" />{/each}
            </mask>
            {#if outlines.length}<rect class="shade" width="1" height="1" mask="url(#outside)" />{/if}
            {#each outlines as outline, i (i)}
              <path class="halo" d={toPath(outline)} /><path class="ink" d={toPath(outline)} />
            {/each}
          </svg>
        </div>
      </div>
    </figure>
  {:else if result && how === 'slider'}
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
  {#if options.drawing}
    <div class="controls">
      <button type="button" class="primary" onclick={() => app.action?.run?.()} disabled={!app.action?.run}>{app.action?.label}</button>
      <button type="button" onclick={undo} disabled={!options.outlines.length} title="Ctrl+Z"><Icon name="undo" /> Undo</button>
      <button type="button" onclick={() => (options.outlines = [])} disabled={!options.outlines.length}>Clear</button>
      <button type="button" class="quiet" onclick={() => (options.drawing = false)}>Cancel</button>
      <span class="hint">Draw again to add another thing.</span>
    </div>
  {:else if !result}
    <div class="controls">
      <button type="button" onclick={() => (options.drawing = true)}><Icon name="pencil" /> Draw around what to keep</button>
      <span class="hint">Only if there are many things in the background.</span>
    </div>
  {:else}
    <div class="controls">
      {#if made.length > 1}
        <label class="check which"><strong>Cutout</strong>
          <select value={result.id} onchange={(e) => (chosen = { id: Number(e.currentTarget.value), newest: newest?.id ?? 0 })}>
            {#each made as { id, outputs, cutout } (id)}<option value={id}>{baseName(outputs[0])}{cutout?.drawn ? ' (drawn)' : ''}</option>{/each}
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

  /* It is drawn beyond the border too: what falls out follows it. */
  .stack svg { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; cursor: crosshair; touch-action: none; }
  .reach { fill: transparent; pointer-events: all; }
  .controls { position: relative; z-index: 1; }
  .shade { fill: rgb(30 43 47 / 0.6); }
  .halo, .ink { fill: none; stroke-linejoin: round; vector-effect: non-scaling-stroke; }
  .halo { stroke: #fff; stroke-width: 5px; }
  .ink { stroke: var(--danger); stroke-width: 2.5px; }

  .controls { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2) 2.5rem; }
  fieldset { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2) var(--space-4); }
  .which { align-items: center; flex-basis: 100%; }
  .which select { min-width: 0; }
  legend { float: left; margin: 0; }
  input[type="color"] { width: 2.5rem; height: var(--control-h); padding: 2px; border: 1px solid var(--line); border-radius: var(--radius); background: var(--surface); }
</style>
