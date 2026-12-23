<script lang="ts">
/** Contact sheets and snapshots: the same videos, with different options. */
import { api, baseName } from '../api';
import { app } from '../state/app.svelte';
import { parseClock } from '../state/time';
import Icon from './Icon.svelte';
import MarkList from './MarkList.svelte';

let { kind }: { kind: 'sheet' | 'snapshots' } = $props();

/** Besides the one that is open. */
let more = $state.raw<string[]>([]);
let columns = $state(5);
let rows = $state(4);
let width = $state(320);
let how = $state<'count' | 'every' | 'at'>('count');
let count = $state(10);
let interval = $state('1:00');
let overwrite = $state(false);

const own = $derived(app.video?.path ?? '');
const videos = $derived([own, ...more.filter((path) => path !== own)]);
const step = $derived(parseClock(interval));

const options = $derived.by((): object | null => {
  if (kind === 'sheet') {
    const whole = [columns, rows, width].every((n) => Number.isInteger(n) && n > 0);
    return whole ? { columns, rows, width } : null;
  }
  if (how === 'count') return Number.isInteger(count) && count > 0 ? { count } : null;
  if (how === 'every') return step ? { every: step } : null;
  return app.draft.moments.length ? { at: app.draft.moments } : null;
});

$effect(() => {
  const body = options && { ...options, videos, overwrite };
  app.generate = body && own ? () => app.run(kind, body) : null;
});

async function add(from: 'videos' | 'folder') {
  await app.attempt(async () => {
    const chosen = await api.pick(from);
    if (chosen.length) more = [...new Set([...more, ...(await api.videos(chosen))])];
  });
}
</script>

<section>
  {#if kind === 'sheet'}
    <h2>Contact sheet</h2>
    <div class="row">
      <label class="field"><span>Across</span><input type="number" min="1" max="20" bind:value={columns} /></label>
      <label class="field"><span>Down</span><input type="number" min="1" max="50" bind:value={rows} /></label>
      <label class="field"><span>Width (px)</span><input type="number" min="64" max="1920" step="10" bind:value={width} /></label>
    </div>
    <p class="hint">{columns * rows || 0} pictures, evenly spaced, in <em>video</em>_sheet.jpg beside each video.</p>
  {:else}
    <h2>Snapshots</h2>
    <fieldset>
      <legend class="visually-hidden">Which moments</legend>
      <div class="row"><label class="check"><input type="radio" value="count" bind:group={how} />This many</label>
        <input type="number" min="1" max="1000" bind:value={count} aria-label="How many" disabled={how !== 'count'} /></div>
      <div class="row"><label class="check"><input type="radio" value="every" bind:group={how} />One every</label>
        <input type="text" class="short" bind:value={interval} aria-label="Time between them" aria-invalid={!step} disabled={how !== 'every'} /></div>
      <label class="check"><input type="radio" value="at" bind:group={how} />At the marked moments</label>
    </fieldset>
    <MarkList button="Mark this picture" empty="No moment is marked yet." />
    <p class="hint">At full size, in the folder <em>video</em>_snapshots beside each video.</p>
  {/if}
</section>

<section>
  <h2>Videos</h2>
  <ul class="files">
    {#each videos as path (path)}
      <li class="file"><span title={path}>{baseName(path)}</span>
        {#if path !== own}
          <button type="button" class="icon quiet" onclick={() => (more = more.filter((p) => p !== path))} aria-label="Remove {baseName(path)}" title="Remove"><Icon name="close" size={16} /></button>
        {/if}
      </li>
    {/each}
  </ul>
  <div class="row">
    <button type="button" onclick={() => add('videos')}>Add videos…</button>
    <button type="button" onclick={() => add('folder')}>Add a folder…</button>
  </div>
  <label class="check"><input type="checkbox" bind:checked={overwrite} />Replace existing results</label>
</section>

<style>
  .files { display: grid; gap: var(--space-1); margin: 0; padding: 0; list-style: none; }
  input[type="number"], .short { width: 5.5rem; }
</style>
