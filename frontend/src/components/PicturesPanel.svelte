<script lang="ts">
/** Contact sheets and snapshots: the same videos, with different options. */
import { app } from '../state/app.svelte';
import { parseClock } from '../state/time';
import FileList from './FileList.svelte';
import MarkList from './MarkList.svelte';

let { kind }: { kind: 'sheet' | 'snapshots' } = $props();

let videos = $state.raw<string[]>([]);
let columns = $state(5);
let rows = $state(4);
let width = $state(320);
let how = $state<'count' | 'every' | 'at'>('count');
let count = $state(10);
let interval = $state('1:00');
let zipped = $state(false);
let overwrite = $state(false);

const step = $derived(parseClock(interval));

const options = $derived.by((): object | null => {
  if (kind === 'sheet') {
    const whole = [columns, rows, width].every((n) => Number.isInteger(n) && n > 0);
    return whole ? { columns, rows, width } : null;
  }
  if (how === 'count') return Number.isInteger(count) && count > 0 ? { count, zipped } : null;
  if (how === 'every') return step ? { every: step, zipped } : null;
  return app.draft.moments.length ? { at: app.draft.moments, zipped } : null;
});

$effect(() => {
  const body = options && { ...options, videos, overwrite };
  app.generate = body && videos.length ? () => app.run(kind, body) : null;
});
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
    <label class="check"><input type="checkbox" bind:checked={zipped} />In one ZIP file</label>
    <p class="hint">At full size, in {zipped ? 'the file' : 'the folder'} <em>video</em>_snapshots{zipped ? '.zip' : ''} beside each video.</p>
  {/if}
</section>

<section>
  <h2>Videos</h2>
  <FileList bind:files={videos} />
  <label class="check"><input type="checkbox" bind:checked={overwrite} />Replace existing results</label>
</section>

<style>
  input[type="number"], .short { width: 5.5rem; }
</style>
