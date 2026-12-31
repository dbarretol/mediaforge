<script lang="ts">
/** Whether a model is on this computer, and the button to download or delete it. */
import type { Job } from '../api';
import { fileSize } from '../state/time';
import Icon from './Icon.svelte';

let {
  name,
  state,
  speakers = false,
  job,
  busy,
  onDownload,
  onRemove,
}: {
  name: string;
  state: { to_download: number; to_download_speakers?: number; size: number };
  /** Whether the models that tell speakers apart are needed as well. */
  speakers?: boolean;
  /** Its download, while it waits or works. */
  job: Job | undefined;
  /** Whether a job may be using the models. */
  busy: boolean;
  onDownload: () => void;
  onRemove: () => void;
} = $props();

const missing = $derived((speakers && state.to_download_speakers) || state.to_download);
</script>

<div class="status">
  <span class={['dot', { ready: !missing }]}><Icon name={missing ? 'down' : 'check'} size={12} /></span>
  <span class="hint">
    {#if job}
      {job.state === 'waiting' ? 'Waiting to download' : `Downloading: ${Math.round(100 * job.progress)}%`}
    {:else if !missing}
      Downloaded, {fileSize(state.size)}
    {:else if !state.to_download}
      Telling speakers apart needs {fileSize(missing)} more
    {:else if state.size}
      Incomplete, {fileSize(missing)} to download
    {:else}
      Not downloaded, {fileSize(missing)}
    {/if}
  </span>
  {#if missing && !job}<button type="button" class="link" onclick={onDownload} aria-label="Download {name}">Download</button>{/if}
  {#if state.size && !job}<button type="button" class="link remove" onclick={onRemove} disabled={busy} aria-label="Delete {name}…" title={busy ? 'Wait until the jobs end' : undefined}>Delete…</button>{/if}
</div>

<style>
  .status { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-1) var(--space-2); padding-left: 1.5rem; }
  .dot { display: grid; place-items: center; width: 1.125rem; height: 1.125rem; border-radius: 50%; background: var(--warn-line); color: var(--ink); }
  .dot.ready { background: var(--ok); color: #fff; }
  .dot :global(svg) { stroke-width: 3; }
  button { font-size: var(--text-xs); }
  .remove, .remove:hover:not(:disabled) { color: var(--muted); }
</style>
