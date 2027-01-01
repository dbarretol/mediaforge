<script lang="ts">
import {
  api,
  baseName,
  cutoutUrl,
  type Job,
  pictureUrl,
  speechUrl,
  stemUrl,
  summaryUrl,
} from '../api';
import { app } from '../state/app.svelte';
import { fileSize } from '../state/time';
import { partName } from '../state/waves';
import Icon from './Icon.svelte';
import Modal from './Modal.svelte';

const NAMES = {
  mux: 'Mux',
  split: 'Split',
  sheet: 'Sheet',
  snapshots: 'Snapshots',
  transcribe: 'Transcript',
  stems: 'Separate',
  archive: 'Archive',
  cutout: 'Cutout',
  speak: 'Speech',
  dialogue: 'Conversation',
  lookup: 'Look up',
  models: 'Download',
  preview: '',
};

let deleting = $state.raw<Job | null>(null);

const jobs = $derived([...app.results].reverse());
/** One at a time, to compare them. */
function alone(e: Event) {
  app.player?.pause();
  for (const other of document.querySelectorAll('audio')) if (other !== e.target) other.pause();
}
const active = (job: Job) => job.state === 'waiting' || job.state === 'working';

async function cancel(job: Job) {
  await app.attempt(async () => {
    await api.cancel(job.id);
    await app.refresh();
  });
}

async function letGo() {
  const job = deleting;
  deleting = null;
  if (job) await app.letGo(job);
}

async function forget() {
  await app.attempt(async () => {
    await api.forget();
    await app.refresh();
  });
}
</script>

{#if jobs.length}
  <section aria-label="Results">
    <h2>Results
      {#if jobs.some((j) => !active(j))}<button type="button" class="link" onclick={forget}>Clear list</button>{/if}
    </h2>
    <ul>
      {#each jobs as job (job.id)}
        <li class={job.state}>
          <span class="name" title={job.outputs[0] ?? job.title}><strong>{NAMES[job.tool]}</strong> {app.jobName(job)}</span>
          {#if active(job)}
            <span class="row">
              <progress value={job.state === 'working' ? job.progress : 0} aria-label="Progress of {job.title}"></progress>
              <span class="muted">{job.state === 'waiting' ? 'Waiting' : `${Math.round(100 * job.progress)}%`}</span>
              <button type="button" class="icon quiet" onclick={() => cancel(job)} aria-label="Stop {job.title}" title="Stop"><Icon name="close" size={16} /></button>
            </span>
            {#if job.stage && job.state === 'working'}<span class="hint">{job.stage}</span>{/if}
          {:else if job.state === 'done'}
            {#each job.notes as note (note)}<p class="note">{note}</p>{/each}
            {#if job.checked}<p class="note checked"><Icon name="check" size={16} /><span>{job.checked}</span></p>{/if}
            {#each job.warnings as warning (warning)}<p class="callout warn">{warning}</p>{/each}
            {#if job.tool === 'sheet' || job.tool === 'archive'}
              <a href={pictureUrl(job.id)} target="_blank"><img src={pictureUrl(job.id)} alt="Contact sheet of {job.title}" loading="lazy" /></a>
            {/if}
            {#if job.tool === 'cutout'}
              <a href={cutoutUrl(job.id)} target="_blank"><img class="checkers" src={cutoutUrl(job.id)} alt="{job.title} without its background" loading="lazy" /></a>
            {/if}
            {#if (job.tool === 'speak' || job.tool === 'dialogue') && !app.script}<audio controls preload="metadata" src={speechUrl(job.id)} aria-label={app.jobName(job)}></audio>{/if}
            {#if job.tool === 'stems' && job.outputs.at(-1) !== app.stems?.files.at(-1)}
              {#each job.outputs.map(partName) as part, i (part)}
                <span class="part"><span>{part}</span><audio controls preload="metadata" src={stemUrl(job.id, i)} onplay={alone} aria-label="{part} of {job.title}"></audio></span>
              {/each}
            {/if}
            <span class="row">
              {#if job.outputs.length}<button type="button" class="link" onclick={() => app.attempt(async () => { await api.reveal(job.outputs[0]); })}>Show in folder</button>{/if}
              {#if job.outputs.length && (job.tool === 'archive' || job.tool === 'lookup')}<a href={summaryUrl(job.id)} target="_blank">Watch the summary</a>{/if}
              {#if job.tool === 'cutout' && job.source !== app.video?.path}<button type="button" class="link" onclick={() => app.attempt(() => app.compare(job))}>Compare</button>{/if}
              {#if job.tool === 'stems' && job.outputs.at(-1) !== app.stems?.files.at(-1)}<button type="button" class="link" onclick={() => app.attempt(() => app.showStems(job))}>See the waves</button>{/if}
              {#if job.tool === 'transcribe'}<button type="button" class="link" onclick={() => app.attempt(() => app.reviewJob(job))}>Read or correct</button>{/if}
            </span>
            {#if job.original}<button type="button" class="danger" onclick={() => (deleting = job)}><Icon name="trash" size={16} /> Delete the original…</button>{/if}
          {:else if job.state === 'cancelled'}
            <span class="muted">{job.tool === 'models' ? 'Stopped. What was already complete stays.' : 'Stopped. Nothing was written.'}</span>
          {:else}
            <p class="callout error">{job.error}</p>
          {/if}
        </li>
      {/each}
    </ul>
  </section>
{:else}
  <section><p class="hint">What you make appears here.</p></section>
{/if}

{#if deleting?.original}
  <Modal title="Delete the original of {baseName(deleting.original.path)}?" onClose={() => (deleting = null)} onSubmit={letGo}>
    <p class="path">{deleting.original.path} ({fileSize(deleting.original.size)})</p>
    {#each deleting.warnings as warning (warning)}<p class="callout warn">{warning}</p>{/each}
    <p>The video goes to the Recycle Bin. Only its archive stays, and the video cannot be rebuilt from it. The space is free once you empty the Recycle Bin.</p>
    <p class="hint">The archive is checked again first. If the video does not fit in the Recycle Bin, Windows asks before deleting it for good.</p>
    {#snippet buttons()}<button type="submit" class="danger solid">Move to the Recycle Bin</button>{/snippet}
  </Modal>
{/if}

<style>
  h2 { display: flex; justify-content: space-between; align-items: baseline; }
  ul { display: grid; gap: var(--space-3); margin: 0; padding: 0; list-style: none; font-size: var(--text-sm); }
  li { display: grid; justify-items: start; gap: var(--space-1); }
  .name { overflow-wrap: anywhere; }
  .row { width: 100%; }
  progress { flex: 1; min-width: 0; accent-color: var(--accent); }
  img { display: block; max-width: 100%; border-radius: var(--radius); }
  audio { width: 100%; height: 2.25rem; }
  .part { display: grid; grid-template-columns: 3.25rem minmax(0, 1fr); align-items: center; width: 100%; }
  .checkers { max-height: 14rem; }
  .row { column-gap: var(--space-3); }
  a { color: var(--accent); font-weight: 600; }
  .note { overflow-wrap: anywhere; }
  .checked { display: grid; grid-template-columns: auto 1fr; gap: var(--space-1); align-items: start; }
  .callout { white-space: pre-line; overflow-wrap: anywhere; }
</style>
