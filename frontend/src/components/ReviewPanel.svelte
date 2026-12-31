<script lang="ts">
/** The transcript beside the recording: it follows what is heard, and can be corrected. */
import { tick } from 'svelte';
import { api, baseName } from '../api';
import { app } from '../state/app.svelte';
import type { Review } from '../state/review.svelte';
import { clock } from '../state/time';
import {
  confirm,
  DOUBTFUL,
  giveRest,
  joinBefore,
  LENGTHS,
  lengthOf,
  type Place,
  placeAt,
  regroup,
  retext,
  setSpeaker,
  splitAt,
  textOf,
} from '../state/transcript';
import Modal from './Modal.svelte';

let { review }: { review: Review } = $props();

let list: HTMLElement;
let following = $state(true);
let chosen = $state.raw<{ from: Place; to: Place } | null>(null);

const { exact, original, file, subtitles } = $derived(review.transcript);
const paragraphs = $derived(review.text.paragraphs);
const names = $derived(review.text.names);
const people = $derived(
  [
    ...new Set([
      ...paragraphs.flatMap((p) => p.map((word) => word[4])).filter((n) => n !== null),
      ...Object.keys(names).map(Number),
    ]),
  ].sort((a, b) => a - b),
);
const nameOf = (speaker: number) => names[speaker] || `Speaker ${speaker}`;
const untouched = $derived(paragraphs === original && !Object.keys(names).length);
const count = $derived.by(() => {
  if (!chosen) return 0;
  const { from, to } = chosen;
  return paragraphs.reduce((sum, paragraph, p) => {
    if (p < from.p || p > to.p) return sum;
    return sum + (p === to.p ? to.w + 1 : paragraph.length) - (p === from.p ? from.w : 0);
  }, 0);
});

$effect(() => {
  app.generate = null;
});

// Only two elements change with each word: drawing thousands of them again would be slow.
const heard = $derived(placeAt(paragraphs, app.moment));
const heardP = $derived(heard?.p ?? -1);
const heardW = $derived(heard?.w ?? -1);
$effect(() => {
  void paragraphs;
  void review.editing;
  const block = list.children[heardP];
  if (!block) return;
  const mark = (exact && block.querySelectorAll('[data-w]')[heardW]) || block;
  mark.classList.add('now');
  if (following && review.editing === null) mark.scrollIntoView({ block: 'nearest' });
  return () => mark.classList.remove('now');
});

function place(node: Node): Place | null {
  const word = (node instanceof Element ? node : node.parentElement)?.closest<HTMLElement>(
    '[data-w]',
  );
  const block = word?.closest<HTMLElement>('[data-p]');
  return word && block ? { p: Number(block.dataset.p), w: Number(word.dataset.w) } : null;
}

function onselectionchange() {
  const selection = document.getSelection();
  if (!selection?.rangeCount) return;
  const range = selection.getRangeAt(0);
  // Using the buttons and lists of the panel does not change what was chosen.
  if (!list.contains(range.commonAncestorContainer)) return;
  chosen = null;
  if (range.collapsed) return;
  const words = [...list.querySelectorAll<HTMLElement>('[data-w]')].filter((word) => {
    if (!range.intersectsNode(word)) return false;
    // Touching the edge of a word is not choosing it.
    const inside = document.createRange();
    inside.selectNodeContents(word);
    return (
      range.compareBoundaryPoints(Range.START_TO_END, inside) > 0 &&
      range.compareBoundaryPoints(Range.END_TO_START, inside) < 0
    );
  });
  const from = words[0] && place(words[0]);
  const to = words.length ? place(words[words.length - 1]) : null;
  if (from && to) chosen = { from, to };
}

function onclick(e: MouseEvent) {
  if (!document.getSelection()?.isCollapsed) return;
  const at = place(e.target as Node);
  if (!at) return;
  following = true;
  // The time of a single word is not known in older transcripts.
  app.player?.seek(paragraphs[at.p][exact ? at.w : 0][0]);
}

// --- Who speaks ---

/** The person whose name is asked for. */
let naming = $state.raw<{
  speaker: number;
  /** Not in the list yet. */
  isNew: boolean;
  /** The words to give them. */
  range: { from: Place; to: Place } | null;
} | null>(null);
let name = $state('');
let rest = $state(false);
const loose = $derived(paragraphs.filter((paragraph) => paragraph[0][4] === null).length);

function askName(speaker: number | null, range: { from: Place; to: Place } | null = null) {
  name = speaker === null ? '' : (names[speaker] ?? '');
  // The first person is often the only one.
  rest = !people.length;
  naming = {
    speaker: speaker ?? Math.max(0, ...people) + 1,
    isNew: speaker === null,
    range,
  };
}

function acceptName() {
  if (!naming) return;
  const { speaker, range, isNew } = naming;
  naming = null;
  let next = paragraphs;
  if (range) next = setSpeaker(next, range.from, range.to, speaker);
  if (isNew && rest) next = giveRest(next, speaker);
  review.change({ paragraphs: next, names: named(speaker, name) });
  forget();
}

function assign(from: Place, to: Place, e: Event & { currentTarget: HTMLSelectElement }) {
  const list = e.currentTarget;
  const { value } = list;
  if (value === 'new' || value === 'rename') {
    const now = paragraphs[from.p][from.w][4];
    list.value = String(now ?? ''); // in case that no name is given
    if (value === 'new') askName(null, { from, to });
    else askName(now);
    return;
  }
  const speaker = value ? Number(value) : null;
  review.change({ paragraphs: setSpeaker(paragraphs, from, to, speaker) });
  forget();
}

// --- The paragraphs ---

const seconds = $derived(exact ? lengthOf(paragraphs) : null);

function divide(from: Place) {
  review.change({
    paragraphs: from.w ? splitAt(paragraphs, from) : joinBefore(paragraphs, from.p),
  });
  forget();
}

function check() {
  if (chosen) review.change({ paragraphs: confirm(paragraphs, chosen.from, chosen.to) });
  forget();
}

function forget() {
  chosen = null;
  document.getSelection()?.removeAllRanges();
}

function named(speaker: number, text: string): Record<number, string> {
  const { [speaker]: before = '', ...others } = names;
  const clean = text.trim().replace(/\s+/g, ' ');
  if (clean === before) return names;
  return clean ? { ...others, [speaker]: clean } : others;
}

// --- Correcting a paragraph ---

function edit(p: number) {
  app.player?.pause();
  forget();
  review.editing = p;
}

/** Ready to type, as tall as its text. */
function box(area: HTMLTextAreaElement) {
  app.player?.pause();
  area.focus({ preventScroll: true });
  area.scrollIntoView({ block: 'nearest' });
}

function accept(p: number, text: string) {
  if (review.editing !== p) return; // Esc was pressed
  review.editing = null;
  const next = retext(paragraphs, p, text);
  if (!next.length) app.say('Leave at least one word in the transcript.');
  else review.change({ paragraphs: next });
}

async function onkeydown(e: KeyboardEvent, p: number) {
  const accepts = e.key === 'Enter' && (e.ctrlKey || e.metaKey);
  if (e.key !== 'Escape' && !accepts) return;
  e.preventDefault();
  if (accepts) accept(p, (e.currentTarget as HTMLTextAreaElement).value);
  else review.editing = null;
  await tick();
  list.children[p]?.querySelector<HTMLElement>('.edit')?.focus({ preventScroll: true });
}

async function reopen() {
  review.discard();
  await app.attempt(() => app.openReview(file));
}
</script>

<svelte:document {onselectionchange} />

<div class="head">
  <button type="button" class="link" onclick={() => app.leaveReview()}>Back to the tools</button>
  <span class="muted" role="status">{review.problem ? 'Not saved' : review.pending ? 'Saving…' : 'Saved'}</span>
  <span class="space"></span>
  {#if !following}<button type="button" onclick={() => (following = true)}>Follow the sound</button>{/if}
  <button type="button" class="link" onclick={() => app.attempt(async () => { await api.reveal(file); })}>Show in folder</button>
</div>

{#if review.problem}
  <div class="callout error" role="alert">
    <p>{review.problem} Your last changes are not saved.</p>
    <div class="row">
      {#if review.changed.length}<button type="button" onclick={() => review.agree()}>Replace it with this text</button>
      {:else}<button type="button" onclick={() => review.flush()}>Try again</button>{/if}
      <button type="button" class="danger" onclick={reopen}>Discard them and open it again</button>
    </div>
  </div>
{:else if review.locked}
  <div class="callout warn">
    <p>{review.changed.map(baseName).join(' and ')} was edited outside mediaforge. To correct the text here, that has to be replaced with what you see.</p>
    <button type="button" onclick={() => review.agree()}>Replace it when I correct something</button>
  </div>
{/if}
{#if !exact}
  <p class="callout warn">An earlier version made this transcript, without the time of each word: only the paragraph is followed, and what you correct does not reach the subtitles. Transcribe it again to have them.</p>
{/if}

<details class="people">
  <summary>People ({people.length})</summary>
  {#each people as speaker (speaker)}
    <label class="field"><span>Speaker {speaker}</span>
      <input type="text" value={names[speaker] ?? ''} placeholder="Name" maxlength="100" disabled={review.locked} onchange={(e) => review.change({ names: named(speaker, e.currentTarget.value) })} /></label>
  {/each}
  <button type="button" disabled={review.locked} onclick={() => askName(null)}>Add a person…</button>
  <p class="hint">Changes reach the Markdown{subtitles ? ' and the subtitles' : ''} by themselves. What the model wrote is kept.</p>
  <button type="button" disabled={untouched || review.locked} onclick={() => review.change({ paragraphs: original, names: {} })}>Go back to what the model wrote</button>
</details>

<div class="shape">
  {#if exact}
    <label>Paragraphs
      <input type="range" min="0" max={LENGTHS.length - 1} step="1" disabled={review.locked}
        value={LENGTHS.indexOf(seconds ?? 15)} aria-valuetext={seconds ? `About ${seconds} seconds` : 'Divided by hand'}
        onchange={(e) => review.change({ paragraphs: regroup(paragraphs, LENGTHS[Number(e.currentTarget.value)]) })} />
      <span class="muted">{seconds ? `about ${seconds} s` : 'divided by hand'}</span></label>
  {/if}
  <span class="hint">Double-click a word, or select several, to split there or say whose they are.</span>
</div>

<!-- svelte-ignore a11y_click_events_have_key_events (the time of each paragraph is a button) -->
<!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
<ol bind:this={list} {onclick}
  onwheel={() => (following = false)} ontouchmove={() => (following = false)}
  onpointerdown={(e) => { if (e.target === list) following = false; }}>
  {#each paragraphs as paragraph, p (p)}
    {const start = $derived(paragraph[0][0])}
    <li data-p={p}>
      <div class="who">
        <button type="button" class="link time" onclick={() => { following = true; app.player?.seek(start); }} title="Go there">{clock(start, 0)}</button>
        <select value={paragraph[0][4] ?? ''} disabled={review.locked} aria-label="Who speaks at {clock(start, 0)}"
          onchange={(e) => assign({ p, w: 0 }, { p, w: paragraph.length - 1 }, e)}>{@render options(paragraph[0][4])}</select>
        <button type="button" class="link edit" disabled={review.locked} onclick={() => edit(p)} aria-label="Correct the paragraph at {clock(start, 0)}">Correct</button>
      </div>
      {#if review.editing === p}
        <textarea {@attach box} value={textOf(paragraph)} aria-label="Text of the paragraph at {clock(start, 0)}"
          onblur={(e) => accept(p, e.currentTarget.value)} onkeydown={(e) => onkeydown(e, p)}></textarea>
        <p class="hint">Ctrl+Enter accepts, Esc leaves it as it was, Ctrl+Space plays. A new line starts a paragraph.</p>
      {:else}
        <p class="text">{#each paragraph as word, w (w)}<span data-w={w} class={{ doubtful: word[3] !== null && word[3] < DOUBTFUL }}>{word[2]}</span>{' '}{/each}</p>
      {/if}
    </li>
  {/each}
</ol>

{#if chosen && !review.locked}
  {const { from, to } = $derived(chosen)}
  <div class="chosen">
    <span>{count} {count === 1 ? 'word' : 'words'}</span>
    <label>Said by
      <select value="choose" onchange={(e) => assign(from, to, e)}><option value="choose" disabled>Choose…</option>{@render options(null)}</select></label>
    {#if from.w || from.p}<button type="button" onclick={() => divide(from)}>{from.w ? 'Split here' : 'Join to the one above'}</button>{/if}
    <button type="button" onclick={check} title="They are no longer marked as doubtful">Mark as right</button>
  </div>
{/if}

{#if naming}
  <Modal title={naming.isNew ? 'Who speaks?' : `Rename ${nameOf(naming.speaker)}`} onClose={() => (naming = null)} onSubmit={acceptName}>
    <label class="field"><span>Name</span>
      <input type="text" bind:value={name} maxlength="100" placeholder="Speaker {naming.speaker}" autocomplete="off" /></label>
    {#if naming.isNew && loose}
      <label class="check"><input type="checkbox" bind:checked={rest} />
        <span>They say everything that has no speaker yet<span class="hint">For a recording with one person, this is all of it.</span></span></label>
    {/if}
    {#snippet buttons()}<button type="submit" class="primary">{naming?.isNew ? 'Add' : 'Rename'}</button>{/snippet}
  </Modal>
{/if}

{#snippet options(now: number | null)}
  <option value="">No speaker</option>
  {#each people as speaker (speaker)}<option value={speaker}>{nameOf(speaker)}</option>{/each}
  <option value="new">Add a person…</option>
  {#if now !== null}<option value="rename">Rename {nameOf(now)}…</option>{/if}
{/snippet}

<style>
  .head, .chosen { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-3); padding: var(--space-2) var(--space-4); border-bottom: 1px solid var(--line); font-size: var(--text-sm); }
  .head { min-height: 3rem; }
  .space { flex: 1; }
  .shape { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-1) var(--space-3); padding: var(--space-2) var(--space-4); border-bottom: 1px solid var(--line-soft); font-size: var(--text-sm); }
  .shape label { display: flex; align-items: center; gap: var(--space-2); }
  .callout { display: grid; justify-items: start; gap: var(--space-2); margin: var(--space-2) var(--space-4) 0; }
  .people { flex: none; max-height: 40%; overflow-y: auto; padding: var(--space-3) var(--space-4); border-bottom: 1px solid var(--line-soft); }
  ol { flex: 1; min-height: 6rem; overflow-y: auto; margin: 0; padding: var(--space-2) var(--space-4) var(--space-4); list-style: none; }
  /* Long recordings have hundreds: those out of sight are not laid out. */
  li { padding: var(--space-2) 0; content-visibility: auto; contain-intrinsic-size: auto 8rem; }
  .who { display: flex; align-items: center; gap: var(--space-3); font-size: var(--text-sm); }
  .who select { min-height: 1.5rem; max-width: 14rem; padding: 0; border-color: transparent; background: none; font-weight: 600; }
  .who select:hover:not(:disabled) { border-color: var(--line); }
  .time { font-variant-numeric: tabular-nums; }
  .edit { margin-left: auto; }
  .text { line-height: 1.6; overflow-wrap: anywhere; }
  .text span { cursor: pointer; border-radius: 2px; scroll-margin-block: 5rem; }
  .text span:hover { background: var(--sunken); }
  .text .doubtful { background: var(--warn-bg); box-shadow: 0 2px 0 var(--warn-line); }
  /* The class is put by hand, as the sound advances. */
  .text span:global(.now) { background: var(--accent); color: #fff; }
  li:global(.now) .text { box-shadow: -0.5rem 0 0 var(--paper), calc(-0.5rem - 3px) 0 0 var(--accent); }
  textarea { width: 100%; field-sizing: content; min-height: 4rem; padding: var(--space-2); font: inherit; line-height: 1.6; color: var(--ink); border: 1px solid var(--accent); border-radius: var(--radius); background: var(--surface); resize: vertical; }
  .chosen { border-top: 1px solid var(--line); border-bottom: 0; background: var(--accent-bg); }
</style>
