<script lang="ts">
import { api, type Job, pictureUrl } from '../api';
import { app } from '../state/app.svelte';
import Icon from './Icon.svelte';

const NAMES = { mux: 'Mux', split: 'Split', sheet: 'Sheet', snapshots: 'Snapshots', preview: '' };
const jobs = $derived(app.jobs.filter((j) => j.tool !== 'preview').reverse());
const active = (job: Job) => job.state === 'waiting' || job.state === 'working';

async function cancel(job: Job) {
  await app.attempt(async () => {
    await api.cancel(job.id);
    await app.refresh();
  });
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
          {:else if job.state === 'done'}
            {#if job.tool === 'sheet'}
              <a href={pictureUrl(job.id)} target="_blank"><img src={pictureUrl(job.id)} alt="Contact sheet of {job.title}" loading="lazy" /></a>
            {/if}
            <button type="button" class="link" onclick={() => app.attempt(async () => { await api.reveal(job.outputs[0]); })}>Show in folder</button>
          {:else if job.state === 'cancelled'}
            <span class="muted">Stopped. Nothing was written.</span>
          {:else}
            <p class="callout error">{job.error}</p>
          {/if}
        </li>
      {/each}
    </ul>
  </section>
{/if}

<style>
  h2 { display: flex; justify-content: space-between; align-items: baseline; }
  ul { display: grid; gap: var(--space-3); margin: 0; padding: 0; list-style: none; font-size: var(--text-sm); }
  li { display: grid; justify-items: start; gap: var(--space-1); }
  .name { overflow-wrap: anywhere; }
  .row { width: 100%; }
  progress { flex: 1; min-width: 0; accent-color: var(--accent); }
  img { display: block; max-width: 100%; border-radius: var(--radius); }
  .callout { white-space: pre-line; overflow-wrap: anywhere; }
</style>
