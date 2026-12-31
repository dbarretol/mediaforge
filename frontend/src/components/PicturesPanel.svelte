<script lang="ts">
/** Contact sheets and snapshots: the same videos, with different options. */
import { app } from '../state/app.svelte';
import { parseClock } from '../state/time';
import FileList from './FileList.svelte';
import MarkList from './MarkList.svelte';

let { kind }: { kind: 'sheet' | 'snapshots' } = $props();

let videos = $state.raw<string[]>([]);
const sheet = app.options.sheet;
const shots = app.options.snapshots;
const shared = $derived(kind === 'sheet' ? sheet : shots);

const step = $derived(parseClock(shots.interval));

const chosen = $derived.by((): object | null => {
  if (kind === 'sheet') {
    const { columns, rows, width } = sheet;
    const whole = [columns, rows, width].every((n) => Number.isInteger(n) && n > 0);
    return whole ? { columns, rows, width } : null;
  }
  const { how, count, zipped } = shots;
  if (how === 'count') return Number.isInteger(count) && count > 0 ? { count, zipped } : null;
  if (how === 'every') return step ? { every: step, zipped } : null;
  return app.draft.moments.length ? { at: app.draft.moments, zipped } : null;
});

$effect(() => {
  const body = chosen && { ...chosen, videos, overwrite: shared.overwrite };
  const unmarked = kind === 'snapshots' && shots.how === 'at';
  return app.offer({
    label:
      kind === 'sheet'
        ? videos.length > 1
          ? `Make ${videos.length} sheets`
          : 'Make the sheet'
        : 'Take the snapshots',
    run: body && videos.length ? () => app.run(kind, body) : null,
    why: chosen ? undefined : unmarked ? 'Mark the first moment.' : 'A number is missing.',
  });
});
</script>

<section>
  {#if kind === 'sheet'}
    <h2>Pictures in the sheet</h2>
    <div class="row">
      <label class="field"><span>Across</span><input type="number" min="1" max="20" bind:value={sheet.columns} /></label>
      <label class="field"><span>Down</span><input type="number" min="1" max="50" bind:value={sheet.rows} /></label>
      <label class="field"><span>Width (px)</span><input type="number" min="64" max="1920" step="10" bind:value={sheet.width} /></label>
    </div>
    <p class="hint">{sheet.columns * sheet.rows || 0} pictures, evenly spaced, in <em>video</em>_sheet.jpg beside each video.</p>
  {:else}
    <h2>Which moments</h2>
    <fieldset>
      <legend class="visually-hidden">Which moments</legend>
      <div class="row"><label class="check"><input type="radio" value="count" bind:group={shots.how} />This many</label>
        <input type="number" min="1" max="1000" bind:value={shots.count} aria-label="How many" disabled={shots.how !== 'count'} /></div>
      <div class="row"><label class="check"><input type="radio" value="every" bind:group={shots.how} />One every</label>
        <input type="text" class="short" bind:value={shots.interval} aria-label="Time between them" aria-invalid={!step} disabled={shots.how !== 'every'} /></div>
      <label class="check"><input type="radio" value="at" bind:group={shots.how} />At the marked moments</label>
    </fieldset>
    <MarkList button="Mark this picture" empty="No moment is marked yet." />
    <label class="check"><input type="checkbox" bind:checked={shots.zipped} />In one ZIP file</label>
    <p class="hint">At full size, in {shots.zipped ? 'the file' : 'the folder'} <em>video</em>_snapshots{shots.zipped ? '.zip' : ''} beside each video.</p>
  {/if}
</section>

<section>
  <h2>Videos</h2>
  <FileList bind:files={videos} bind:more={shared.more} />
  <label class="check"><input type="checkbox" bind:checked={shared.overwrite} />Replace existing results</label>
</section>

<style>
  input[type="number"], .short { width: 5.5rem; }
</style>
