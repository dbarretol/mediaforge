<script lang="ts">
import { api, type Defaults, type StemModel } from '../api';
import { app } from '../state/app.svelte';
import { fileSize } from '../state/time';
import { several } from '../state/tools';
import FileList from './FileList.svelte';
import Icon from './Icon.svelte';
import Modal from './Modal.svelte';
import ModelStatus from './ModelStatus.svelte';

const MODEL: StemModel = 'demucs';
const NAME = 'HTDemucs 6s';

let files = $state.raw<string[]>([]);
const options = app.options.stems;
let found = $state.raw<Defaults['stem_models'][StemModel] | null>(null);
let removing = $state(false);

const tracks = $derived(files.length === 1 ? (app.video?.sounds ?? []) : []);
const silent = $derived(files.length === 1 && !app.video?.sounds.length);

// Again when a job ends: by then the model may be here.
const ended = $derived(
  app.jobs.filter(
    (j) => ['stems', 'models'].includes(j.tool) && !['waiting', 'working'].includes(j.state),
  ).length,
);
$effect(() => {
  void ended;
  void app.attempt(look);
});
async function look() {
  found = (await api.defaults()).stem_models[MODEL];
}

const active = $derived(app.jobs.filter((j) => ['waiting', 'working'].includes(j.state)));
const busy = $derived(active.some((j) => ['models', 'stems'].includes(j.tool)));
const download = $derived(found?.to_download);

async function getModel() {
  await app.attempt(async () => {
    await api.downloadModels(MODEL);
    await app.refresh();
  });
}

async function removeModel() {
  removing = false;
  await app.attempt(async () => {
    const { size, freed } = await api.removeModels(MODEL);
    const rest = freed < size ? ` Another copy still uses ${fileSize(size - freed)}.` : '';
    app.say(`${NAME} deleted. Space freed: ${fileSize(freed)}.${rest}`);
  });
  await app.attempt(look);
}

async function pickFolder() {
  await app.attempt(async () => {
    const [folder] = await api.pick('folder');
    if (folder) options.outputDir = folder;
  });
}

$effect(() => {
  const body = {
    songs: files,
    format: options.format,
    track: tracks.length > 1 ? options.track : 1,
    output_dir: options.outputDir,
    overwrite: options.overwrite,
  };
  return app.offer({
    label: several(download ? 'Download and separate' : 'Separate', files.length, 'files'),
    run: files.length && !silent ? () => app.run('stems', body) : null,
    why: silent ? 'This video has no audio.' : undefined,
  });
});
</script>

<section>
  <h2>Separate the voice from the music</h2>
  {#if silent}<p class="callout warn">This video has no audio.</p>{/if}
  <p class="hint">You get two files as long as the song: one with the voice, and one with all the instruments. A little of one can be heard in the other.</p>
  <fieldset>
    <legend>Model</legend>
    <span>{NAME}</span>
    {#if found}
      <ModelStatus name={NAME} state={found} {busy}
        job={active.find((j) => j.tool === 'models' && j.title === NAME)}
        onDownload={getModel} onRemove={() => (removing = true)} />
    {/if}
  </fieldset>
  {#if found && download}
    <p class="callout warn">It is downloaded first ({fileSize(download)}), from Hugging Face. {found.licence}</p>
  {/if}
  <fieldset>
    <legend>Save as</legend>
    <label class="check"><input type="radio" value="wav" bind:group={options.format} />
      <span>WAV<span class="hint">Loses nothing, and opens everywhere.</span></span></label>
    <label class="check"><input type="radio" value="flac" bind:group={options.format} />
      <span>FLAC<span class="hint">Loses nothing either, and takes less.</span></span></label>
    <label class="check"><input type="radio" value="m4a" bind:group={options.format} />
      <span>M4A<span class="hint">Several times smaller, for a little loss.</span></span></label>
  </fieldset>
  {#if tracks.length > 1}
    <label class="field"><span>Audio track</span>
      <select bind:value={options.track}>
        {#each tracks as sound, i (sound.index)}<option value={i + 1}>{i + 1}: {sound.codec}, {sound.channels} ch</option>{/each}
      </select>
    </label>
  {/if}
  <p class="hint">All the work is done on this computer. A song of 4 minutes takes about a minute and a half.</p>
</section>

<section>
  <h2>Files</h2>
  <FileList bind:files bind:more={options.more} kind="songs" />
  <label class="check"><input type="checkbox" bind:checked={options.overwrite} />Replace existing results</label>
  <details open={Boolean(options.outputDir)}>
    <summary>Where the results go</summary>
    <div class="row">
      <button type="button" onclick={pickFolder}><Icon name="folder" /> Another folder…</button>
      {#if options.outputDir}<button type="button" class="quiet" onclick={() => (options.outputDir = null)}>Beside each file</button>{/if}
    </div>
    <p class="path">{options.outputDir ?? 'Beside each file.'}</p>
    <p class="hint">They are called <em>name</em>_vocals.{options.format} and <em>name</em>_instrumental.{options.format}.</p>
  </details>
</section>

{#if removing && found}
  <Modal title="Delete {NAME}?" onClose={() => (removing = false)} onSubmit={removeModel}>
    <p>This frees {fileSize(found.size)}. The songs that you separated stay.</p>
    <p class="hint">It is downloaded again when you need it.</p>
    {#snippet buttons()}<button type="submit" class="danger solid">Delete</button>{/snippet}
  </Modal>
{/if}

<style>
  .callout { overflow-wrap: anywhere; }
</style>
