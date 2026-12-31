<script lang="ts">
import { api, type Defaults, type SpeechModel } from '../api';
import { app } from '../state/app.svelte';
import { fileSize } from '../state/time';
import FileList from './FileList.svelte';
import Icon from './Icon.svelte';
import Modal from './Modal.svelte';
import Tip from './Tip.svelte';

const NAMES: Record<SpeechModel, string> = { parakeet: 'Parakeet', cohere: 'Cohere 2' };
const MODELS = Object.keys(NAMES) as SpeechModel[];

let files = $state.raw<string[]>([]);
let model = $state<SpeechModel>('parakeet');
let speakers = $state<'none' | 'count' | 'auto'>('none');
let count = $state(2);
let subtitles = $state(false);
let track = $state(1);
let overwrite = $state(false);
let defaults = $state.raw<Defaults | null>(null);
let removing = $state(false);
let which = $state<SpeechModel | 'all'>('all');

const tracks = $derived(files.length === 1 ? (app.video?.sounds ?? []) : []);
const silent = $derived(files.length === 1 && !app.video?.sounds.length);
const people = $derived(speakers === 'none' ? null : speakers === 'auto' ? 'auto' : count);
const valid = $derived(
  speakers !== 'count' || (Number.isInteger(count) && count >= 1 && count <= 20),
);

// Again when a job ends: by then the models may be here.
const ended = $derived(
  app.jobs.filter(
    (j) => ['transcribe', 'models'].includes(j.tool) && !['waiting', 'working'].includes(j.state),
  ).length,
);
$effect(() => {
  void ended;
  void app.attempt(look);
});
async function look() {
  defaults = await api.defaults();
}
const downloading = $derived(
  app.jobs.some((j) => j.tool === 'models' && ['waiting', 'working'].includes(j.state)),
);

async function getModels() {
  await app.attempt(async () => {
    await api.downloadModels(model, speakers !== 'none');
    await app.refresh();
  });
}

async function removeModels() {
  removing = false;
  await app.attempt(async () => {
    const { size, freed } = await api.removeModels(which === 'all' ? null : which);
    const rest = freed < size ? ` Another copy still uses ${fileSize(size - freed)}.` : '';
    app.say(
      `${which === 'all' ? 'Speech models' : NAMES[which]} deleted. Space freed: ${fileSize(freed)}.${rest}`,
    );
  });
  await app.attempt(look);
}
const download = $derived(
  defaults?.models[model][speakers === 'none' ? 'to_download' : 'to_download_speakers'],
);

$effect(() => {
  const body = {
    videos: files,
    model,
    speakers: people,
    subtitles,
    track: tracks.length > 1 ? track : 1,
    overwrite,
  };
  app.generate = files.length && valid && !silent ? () => app.run('transcribe', body) : null;
});
</script>

<section>
  <h2>Transcript</h2>
  {#if silent}<p class="callout warn">This video has no audio.</p>{/if}
  <fieldset>
    <legend>Model</legend>
    <div class="choice"><label class="check"><input type="radio" value="parakeet" bind:group={model} />
      <span>Parakeet<span class="hint">The usual one. For mixed languages, or if you are not sure.</span></span></label>
      <Tip about="Parakeet"><strong>Parakeet</strong>
        <ul>
          <li>Copes better with recordings that mix English and Spanish.</li>
          <li>Marks the words that it is least sure of, so that you can check them.</li>
          <li>Makes more mistakes than Cohere 2 in English. In Spanish they are about even.</li>
          <li>In a talk in Spanish, now and then a sentence comes out in English.</li>
          <li>Takes 660 MB, and does not need a graphics card.</li>
        </ul></Tip></div>
    <div class="choice"><label class="check"><input type="radio" value="cohere" bind:group={model} />
      <span>Cohere 2<span class="hint">For recordings in one language, above all in English.</span></span></label>
      <Tip about="Cohere 2"><strong>Cohere 2</strong>
        <ul>
          <li>Makes fewer mistakes in English. In Spanish they are about even.</li>
          <li>Where languages are mixed, it can leave sentences out. What it misses is listened to again, but not all is recovered.</li>
          <li>Does not say which words are doubtful: check what matters against the recording.</li>
          <li>Takes 1.4 GB. You can delete it when you finish.</li>
          <li>Uses the graphics card. Without a suitable one, it takes about twice as long.</li>
        </ul></Tip></div>
  </fieldset>
  <fieldset>
    <legend>Say who speaks</legend>
    <label class="check"><input type="radio" value="none" bind:group={speakers} />No</label>
    <div class="row"><label class="check"><input type="radio" value="count" bind:group={speakers} />This many people</label>
      <input type="number" min="1" max="20" bind:value={count} aria-label="How many people" aria-invalid={!valid} disabled={speakers !== 'count'} /></div>
    <label class="check"><input type="radio" value="auto" bind:group={speakers} />
      <span>Guess how many<span class="hint">Good with clear recordings, such as online meetings. It takes at least twice as long.</span></span></label>
  </fieldset>
  <label class="check"><input type="checkbox" bind:checked={subtitles} />Subtitles as well (.srt)</label>
  {#if tracks.length > 1}
    <label class="field"><span>Audio track</span>
      <select bind:value={track}>
        {#each tracks as sound, i (sound.index)}<option value={i + 1}>{i + 1}: {sound.codec}, {sound.channels} ch</option>{/each}
      </select>
    </label>
  {/if}
  <p class="hint">In English or Spanish, in <em>name</em>_transcript.md beside each file. All the work is done on this computer. An hour of speech takes several minutes.</p>
  {#if download}
    <p class="callout warn">The first time, this downloads the speech models ({fileSize(download)}) from Hugging Face.</p>
  {/if}
  {#if defaults && (download || defaults.models_size)}
    <div class="row">
      {#if download}<button type="button" onclick={getModels} disabled={downloading}>Download them now</button>{/if}
      {#if defaults.models_size}<button type="button" class="danger" onclick={() => { which = 'all'; removing = true; }} disabled={downloading}><Icon name="trash" size={16} /> Delete speech models ({fileSize(defaults.models_size)})…</button>{/if}
    </div>
  {/if}
</section>

<section>
  <h2>Files</h2>
  <FileList bind:files sounds />
  <label class="check"><input type="checkbox" bind:checked={overwrite} />Replace existing results</label>
</section>

{#if removing && defaults}
  <Modal title="Delete speech models?" onClose={() => (removing = false)} onSubmit={removeModels}>
    <fieldset>
      <legend>Which ones</legend>
      {#each MODELS.filter((one) => defaults?.models[one].size) as one (one)}
        <label class="check"><input type="radio" value={one} bind:group={which} />Only {NAMES[one]} ({fileSize(defaults.models[one].size)})</label>
      {/each}
      <label class="check"><input type="radio" value="all" bind:group={which} />All of them ({fileSize(defaults.models_size)})</label>
    </fieldset>
    <p class="hint">Your transcripts stay. What you delete is downloaded again when you need it.</p>
    {#snippet buttons()}<button type="submit" class="danger solid">Delete</button>{/snippet}
  </Modal>
{/if}

<style>
  input[type="number"] { width: 4.5rem; }
  .choice { display: flex; align-items: start; justify-content: space-between; gap: var(--space-2); }
</style>
