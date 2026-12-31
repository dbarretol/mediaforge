<script lang="ts">
import { api, baseName, type SplitPlan } from '../api';
import { app } from '../state/app.svelte';
import { clock } from '../state/time';
import Icon from './Icon.svelte';
import MarkList from './MarkList.svelte';

const draft = $derived(app.draft);
let plan = $state.raw<SplitPlan | null>(null);
let problem = $state('');
let overwrite = $state(false);
let planning = $state(false);

const body = $derived(
  app.video && draft.cuts.length
    ? {
        video: app.video.path,
        breakpoints: draft.cuts,
        exact: draft.exact,
        output_dir: draft.outputDir,
      }
    : null,
);

const ended = $derived(app.jobs.filter((j) => j.state === 'done').length);
$effect(() => {
  void ended;
  const asked = body;
  if (!asked) {
    plan = null;
    problem = '';
    return;
  }
  let current = true;
  const timer = setTimeout(async () => {
    planning = true;
    try {
      const made = await api.splitPlan(asked);
      if (!current) return;
      plan = made;
      problem = '';
    } catch (error) {
      if (!current) return;
      plan = null;
      problem = (error as Error).message;
    } finally {
      if (current) planning = false;
    }
  }, 200);
  return () => {
    current = false;
    planning = false;
    clearTimeout(timer);
  };
});

const ready = $derived(plan !== null && !planning && (!plan.exists || overwrite));
$effect(() => {
  const asked = body;
  return app.offer({
    label: plan ? `Split into ${plan.parts.length} parts` : 'Split',
    run: ready && asked ? () => app.run('split', { ...asked, overwrite }) : null,
    why: !asked
      ? 'Mark the first cut.'
      : plan?.exists && !overwrite
        ? 'Already made. To repeat it, let it be replaced.'
        : undefined,
  });
});

async function pickFolder() {
  await app.attempt(async () => {
    const [folder] = await api.pick('folder');
    if (folder) app.change({ outputDir: folder });
  });
}

async function pickCuts() {
  await app.attempt(async () => {
    const [path] = await api.pick('cuts');
    if (path) await app.openCuts(path);
  });
}

let replaceList = $state(false);
let listShown = $state(false);
export async function save() {
  if (!body) {
    app.say('There are no cuts to save yet.');
    return;
  }
  listShown = true; // a problem may ask to change something there
  await app.attempt(async () => {
    const { path } = await api.saveCuts({ ...body, overwrite: replaceList });
    app.say(`Saved as ${baseName(path)}, beside the video. The command line can use it too.`);
  });
}

const moved = (part: { start: number; asked: number }) => part.start - part.asked;
</script>

<section>
  <h2>Cuts</h2>
  <MarkList button="Cut here" empty="Go to the first picture of a new part and cut there." />
  <label class="check"><input type="checkbox" checked={draft.exact} onchange={(e) => app.change({ exact: e.currentTarget.checked })} />
    <span>Exact cuts<span class="hint">Slow: the picture is re-encoded. Without it nothing is lost, but each cut moves to the nearest keyframe.</span></span></label>
</section>

<section>
  <h2>Parts {#if planning}<span class="muted" role="status">Looking…</span>{/if}</h2>
  {#if problem}<p class="callout error" role="alert">{problem}</p>{/if}
  {#if plan}
    <table>
      <thead><tr><th>Part</th><th>Starts</th><th>Lasts</th></tr></thead>
      <tbody>
        {#each plan.parts as part, i (part.name)}
          <tr title={part.name}>
            <td>{i + 1}</td>
            <td>{clock(part.start, 1)}{#if Math.abs(moved(part)) >= 0.05}<span class="moved">({moved(part) > 0 ? '+' : '−'}{Math.abs(moved(part)).toFixed(1)} s)</span>{/if}</td>
            <td>{clock(part.end - part.start, 1)}</td>
          </tr>
        {/each}
      </tbody>
    </table>
    {#if plan.notes.length}<ul class="hint">{#each plan.notes as note (note)}<li>{note}</li>{/each}</ul>{/if}
    <p class="path">{plan.folder}</p>
    <div class="row">
      <button type="button" onclick={pickFolder}><Icon name="folder" /> Another folder…</button>
      {#if draft.outputDir}<button type="button" class="quiet" onclick={() => app.change({ outputDir: null })}>The video’s</button>{/if}
    </div>
    {#if plan.exists}
      <label class="check callout warn"><input type="checkbox" bind:checked={overwrite} />Replace existing results</label>
    {/if}
  {:else if !problem}
    <p class="hint">They appear here with the first cut.</p>
  {/if}
</section>

<section>
  <details bind:open={listShown}>
  <summary>Save or open a list of cuts</summary>
  <div class="row">
    <button type="button" onclick={save} disabled={!body}>Save as YAML</button>
    <button type="button" onclick={pickCuts}>Open…</button>
  </div>
  <label class="check"><input type="checkbox" bind:checked={replaceList} />Replace existing results</label>
  </details>
</section>

<style>
  table { width: 100%; border-collapse: collapse; font-size: var(--text-sm); font-variant-numeric: tabular-nums; }
  th { text-align: left; }
  th, td { padding: var(--space-1) var(--space-2) var(--space-1) 0; border-bottom: 1px solid var(--line-soft); }
  .moved { margin-left: var(--space-1); color: var(--warn); }
</style>
