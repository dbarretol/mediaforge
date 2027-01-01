<script lang="ts">
/** The files to work on: the one that is open, and others that can be added. */
import { api, baseName, type FileKind } from '../api';
import { app } from '../state/app.svelte';
import Icon from './Icon.svelte';

let {
  files = $bindable(),
  more = $bindable(),
  kind = 'videos',
}: {
  files: string[];
  /** Those that were added. */
  more: string[];
  kind?: FileKind;
} = $props();

const own = $derived(app.video?.path ?? '');
let deep = $state(false);
$effect(() => {
  files = [own, ...more.filter((path) => path !== own)];
});

async function add(from: FileKind | 'folder') {
  await app.attempt(async () => {
    const chosen = await api.pick(from);
    if (chosen.length) more = [...new Set([...more, ...(await api.videos(chosen, kind, deep))])];
  });
}
</script>

<ul>
  {#each files as path (path)}
    <li class="file"><span title={path}>{baseName(path)}</span>
      {#if path !== own}
        <button type="button" class="icon quiet" onclick={() => (more = more.filter((p) => p !== path))} aria-label="Remove {baseName(path)}" title="Remove"><Icon name="close" size={16} /></button>
      {/if}
    </li>
  {/each}
</ul>
<div class="row">
  <button type="button" onclick={() => add(kind)}>{['recordings', 'songs'].includes(kind) ? 'Add files…' : `Add ${kind}…`}</button>
  <button type="button" onclick={() => add('folder')}>Add a folder…</button>
  <label class="check"><input type="checkbox" bind:checked={deep} />With the folders inside</label>
</div>

<style>
  ul { display: grid; gap: var(--space-1); margin: 0; padding: 0; list-style: none; }
</style>
