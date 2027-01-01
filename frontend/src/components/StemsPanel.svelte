<script lang="ts">
import { api, baseName, type Defaults, type Parts, type StemModel, type Stems } from '../api';
import { app } from '../state/app.svelte';
import { LOUDEST, mixed, summary, volumes } from '../state/mixer';
import { fileSize } from '../state/time';
import { several } from '../state/tools';
import { partName } from '../state/waves';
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
/** What to ask before separating again: the songs with results in this format. */
let asking = $state.raw<{ taken: string[]; number: number } | null>(null);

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
$effect(() => {
  void ended;
  void options.outputDir;
  void app.attempt(() => app.findStems());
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

/** Those without results yet. */
const rest = $derived(files.filter((file) => !asking?.taken.includes(file)));

async function start() {
  await app.attempt(async () => {
    const found = await api.foundStems(files, options.parts, options.format, options.outputDir);
    const taken = found.filter((one) => one.number > 1);
    if (taken.length) asking = { taken: taken.map((one) => one.song), number: taken[0].number };
    else await separate(files);
  });
}

async function separate(songs: string[], existing: { overwrite?: boolean; keep?: boolean } = {}) {
  asking = null;
  await app.run('stems', {
    songs,
    parts: options.parts,
    format: options.format,
    track: tracks.length > 1 ? options.track : 1,
    output_dir: options.outputDir,
    ...existing,
  });
}

const when = new Intl.DateTimeFormat('en-GB', { dateStyle: 'medium', timeStyle: 'short' });
const WHAT = {
  voice: 'Voice and music',
  instruments: 'Each instrument',
  'no-voice': 'Each instrument, without a voice',
};
/** With the instruments there are the voice and the music too. */
const has = (made: Parts, asked: Parts) =>
  made === asked || (made === 'instruments' && asked === 'voice');
function describe({ parts, kind, number, modified }: Stems) {
  const version = number > 1 ? ` (${number})` : '';
  return `${WHAT[parts]}, ${kind.toUpperCase()}${version}, ${when.format(modified * 1000)}`;
}

// --- All the parts at once ---

const mixing = $derived(Boolean(app.stems && options.mixing));
const mix = $derived(mixed(app.stems?.names ?? []));
const levels = $derived(volumes(mix, options.faders));
const changes = $derived(summary(mix, levels, partName));
const nothing = $derived(!levels.some((level) => level > 0));

async function save() {
  if (!app.stems || !app.video) return;
  await app.run('remix', {
    song: app.video.path,
    files: app.stems.files,
    volumes: Object.fromEntries(mix.map((name, i) => [name, levels[i]])),
    format: options.mixFormat,
  });
}

$effect(() => {
  if (mixing)
    return app.offer({
      label: 'Save the mix',
      run: nothing || !changes ? null : save,
      why: nothing
        ? 'Nothing would be heard.'
        : changes
          ? undefined
          : 'It is still as the song: change some volume.',
    });
  return app.offer({
    label: several(
      download
        ? 'Download and separate'
        : files.length === 1 && app.foundStems.some((one) => has(one.parts, options.parts))
          ? 'Separate again'
          : 'Separate',
      files.length,
      'files',
    ),
    run: files.length && !silent ? start : null,
    why: silent ? 'This video has no audio.' : undefined,
  });
});
</script>

{#if app.stems}
  <section>
    <h2>Already separated</h2>
    <p class="hint">Listen to it here, without doing it again.</p>
    {#if app.foundStems.length > 1}
      <label class="field"><span>Result</span>
        <select value={app.stems.files[0]} onchange={(e) => (app.chosenStems = e.currentTarget.value)}>
          {#each app.foundStems as one (one.files[0])}<option value={one.files[0]}>{describe(one)}</option>{/each}
        </select>
      </label>
    {:else}<p>{describe(app.stems)}</p>{/if}
    <button type="button" class="link" onclick={() => app.attempt(async () => { if (app.stems) await api.reveal(app.stems.files[0]); })}>Show in folder</button>
    <fieldset>
      <legend>How to listen</legend>
      <label class="check"><input type="radio" value={false} bind:group={options.mixing} />
        <span>One part at a time</span></label>
      <label class="check"><input type="radio" value={true} bind:group={options.mixing} />
        <span>All at once, as a mixer<span class="hint">Change the volume of each part, and save the result.</span></span></label>
    </fieldset>
  </section>
{/if}

{#if mixing}
<section>
  <h2>Your mix</h2>
  <p>{nothing ? 'Nothing is heard.' : changes ? `The song, ${changes}.` : 'The song as it was. Mute a part, or change its volume.'}</p>
  <p class="hint">100% is as in the song, and {LOUDEST}% the most. Solo leaves only that part, or those that have it.</p>
  {#if changes}<button type="button" class="link" onclick={() => (options.faders = {})}>Back to the volumes of the song</button>{/if}
  <label class="field"><span>Save as</span>
    <select bind:value={options.mixFormat}>
      <option value="wav">WAV: loses nothing</option>
      <option value="flac">FLAC: loses nothing, and takes less</option>
      <option value="m4a">M4A: much smaller, for a little loss</option>
    </select>
  </label>
  <p class="hint">It is called <em>name</em>_mix.{options.mixFormat}, beside the parts. Earlier mixes stay, and the new one gets a number.</p>
</section>
{:else}
<section>
  <h2>Separate a song</h2>
  {#if silent}<p class="callout warn">This video has no audio.</p>{/if}
  <fieldset>
    <legend>What you get</legend>
    <label class="check"><input type="radio" value="voice" bind:group={options.parts} />
      <span>Voice and music only<span class="hint">Two files: the voice, and all the instruments together.</span></span></label>
    <label class="check"><input type="radio" value="instruments" bind:group={options.parts} />
      <span>Voice, music and each instrument<span class="hint">Seven files: those two, and drums, bass, guitar, piano, and other, which has winds, strings and the rest. The piano is the least reliable. In WAV, 4 minutes take about 290 MB.</span></span></label>
    <label class="check"><input type="radio" value="no-voice" bind:group={options.parts} />
      <span>Nobody sings: only the instruments<span class="hint">Five files. Sometimes a melody is taken for a voice: this way it stays in Other.</span></span></label>
  </fieldset>
  <p class="hint">Each file is as long as the song. A little of one can be heard in another.</p>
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
  <details open={Boolean(options.outputDir)}>
    <summary>Where the results go</summary>
    <div class="row">
      <button type="button" onclick={pickFolder}><Icon name="folder" /> Another folder…</button>
      {#if options.outputDir}<button type="button" class="quiet" onclick={() => (options.outputDir = null)}>Beside each file</button>{/if}
    </div>
    <p class="path">{options.outputDir ?? 'Beside each file.'}</p>
    <p class="hint">They are called {#if options.parts === 'no-voice'}<em>name</em>_rest.{options.format}, which is Other, <em>name</em>_drums.{options.format}…{:else}<em>name</em>_vocals.{options.format}, <em>name</em>_instrumental.{options.format}{options.parts === 'voice' ? '.' : '…'}{/if}</p>
  </details>
</section>
{/if}

{#if asking}
  <Modal title={files.length === 1 ? 'This song is already separated' : `${asking.taken.length} of ${files.length} files are already separated`}
    onClose={() => (asking = null)} onSubmit={() => separate(files, { keep: true })}>
    {#if files.length === 1}
      <p class="path">{baseName(files[0])}</p>
      <p>There are some of these files in {options.format.toUpperCase()} already. Keep both, and the new ones end in <strong>_{asking.number}</strong>, or replace what there is?</p>
    {:else}
      <p>They have results in {options.format.toUpperCase()}. Keep both, and the new ones get a number, or replace what there is?</p>
    {/if}
    {#snippet buttons()}
      {#if rest.length}<button type="button" onclick={() => separate(rest)}>Only the other {rest.length}</button>{/if}
      <button type="button" class="danger" onclick={() => separate(files, { overwrite: true })}>Replace</button>
      <button type="submit" class="primary">Keep both</button>
    {/snippet}
  </Modal>
{/if}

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
