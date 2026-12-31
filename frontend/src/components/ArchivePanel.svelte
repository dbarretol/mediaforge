<script lang="ts">
import { api, type Defaults } from '../api';
import { app } from '../state/app.svelte';
import { fileSize } from '../state/time';
import { several } from '../state/tools';
import FileList from './FileList.svelte';

const STORED = 'mediaforge-archive-dir';

let files = $state.raw<string[]>([]);
const options = app.options.archive;
let chosen = $state(localStorage.getItem(STORED));
let defaults = $state.raw<Defaults | null>(null);

$effect(() => {
  void app.attempt(async () => {
    defaults = await api.defaults();
  });
});

const where = $derived({ videos: files, archive_dir: chosen });

$effect(() => {
  const { transcript, overwrite } = options;
  const body = { ...where, transcript, overwrite };
  return app.offer({
    label: several('Archive', files.length, 'videos'),
    run: files.length ? () => app.run('archive', body) : null,
  });
});

async function change() {
  await app.attempt(async () => {
    const [folder] = await api.pick('folder');
    if (!folder) return;
    chosen = folder;
    localStorage.setItem(STORED, folder);
  });
}

function useDefault() {
  chosen = null;
  localStorage.removeItem(STORED);
}
</script>

<section>
  <p class="hint">Keeps the essence of a video that takes too much space: a summary of one minute, pictures, the technical facts and a fingerprint to recognise it later. The video cannot be rebuilt from them.</p>
  <label class="check"><input type="checkbox" bind:checked={options.transcript} />
    <span>Keep what is said as well<span class="hint">Slower, and only if there is speech. It uses Parakeet, as it copes better with mixed languages.{#if defaults?.models.parakeet.to_download}{' '}The first time, it downloads {fileSize(defaults.models.parakeet.to_download)} from Hugging Face.{/if}</span></span></label>
  <p class="hint">Nothing is deleted. Once it is archived, you can choose to delete the original.</p>
</section>

<section>
  <h2>Seen before?</h2>
  <p class="hint">Looks for these videos in the archive, even in another size or quality.</p>
  <button type="button" disabled={!files.length} onclick={() => app.run('lookup', where)}>Look it up</button>
</section>

<section>
  <h2>Videos</h2>
  <FileList bind:files bind:more={options.more} />
  <label class="check"><input type="checkbox" bind:checked={options.overwrite} />Replace existing results</label>
</section>

<section>
  <h2>Archive folder</h2>
  <p class="path">{chosen ?? defaults?.archive_dir ?? ''}</p>
  <div class="row">
    <button type="button" onclick={change}>Change…</button>
    {#if chosen}<button type="button" class="quiet" onclick={useDefault}>Use the usual one</button>{/if}
  </div>
</section>
