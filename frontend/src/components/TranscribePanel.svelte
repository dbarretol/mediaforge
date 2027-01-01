<script lang="ts">
import { api, type Defaults, type SpeechModel, type Transcript } from '../api';
import { app } from '../state/app.svelte';
import { fileSize } from '../state/time';
import { several } from '../state/tools';
import FileList from './FileList.svelte';
import Icon from './Icon.svelte';
import Modal from './Modal.svelte';
import ModelStatus from './ModelStatus.svelte';
import Tip from './Tip.svelte';

const NAMES: Record<SpeechModel, string> = { parakeet: 'Parakeet', cohere: 'Cohere 2' };

let files = $state.raw<string[]>([]);
const options = app.options.transcribe;
const { model, speakers, count } = $derived(options);
let made = $state.raw<Transcript | null>(null);
let unreadable = $state('');
let defaults = $state.raw<Defaults | null>(null);
let removing = $state<SpeechModel | 'all' | null>(null);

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
  unreadable = '';
  try {
    made = await app.findTranscript();
  } catch (error) {
    made = null;
    unreadable = (error as Error).message;
  }
}
async function pickTranscript() {
  await app.attempt(async () => {
    const [path] = await api.pick('transcript');
    if (path) await app.openReview(path);
  });
}
async function pickFolder() {
  await app.attempt(async () => {
    const [folder] = await api.pick('folder');
    if (folder) options.outputDir = folder;
  });
}
const active = $derived(app.jobs.filter((j) => ['waiting', 'working'].includes(j.state)));
const busy = $derived(active.some((j) => ['models', 'transcribe', 'archive'].includes(j.tool)));

async function getModel(which: SpeechModel) {
  await app.attempt(async () => {
    await api.downloadModels(which, speakers !== 'none');
    await app.refresh();
  });
}

async function removeModels() {
  const which = removing;
  removing = null;
  if (!which) return;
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
    subtitles: options.subtitles,
    track: tracks.length > 1 ? options.track : 1,
    output_dir: options.outputDir,
    overwrite: options.overwrite,
  };
  return app.offer({
    label: several(download ? 'Download and transcribe' : 'Transcribe', files.length, 'files'),
    run: files.length && valid && !silent ? () => app.run('transcribe', body) : null,
    why: silent
      ? 'This video has no audio.'
      : valid
        ? undefined
        : 'Say how many people, from 1 to 20.',
  });
});
</script>

{#if made || unreadable}
  <section>
    <h2>Read and correct</h2>
    {#if made}
      <p class="path">{made.file}</p>
      <button type="button" onclick={() => app.attempt(() => app.openReview())}>Open the transcript</button>
    {:else}
      <p class="callout error">{unreadable}</p>
    {/if}
  </section>
{/if}

<section>
  <h2>New transcript</h2>
  {#if silent}<p class="callout warn">This video has no audio.</p>{/if}
  <fieldset>
    <legend>Model</legend>
    <div class="choice"><label class="check"><input type="radio" value="parakeet" bind:group={options.model} />
      <span>Parakeet<span class="hint">The usual one. For mixed languages, or if you are not sure.</span></span></label>
      <Tip about="Parakeet"><strong>Parakeet</strong>
        <ul>
          <li>Copes better with recordings that mix English and Spanish.</li>
          <li>Marks the words that it is least sure of, so that you can check them.</li>
          <li>Makes more mistakes than Cohere 2 in English. In Spanish they are about even.</li>
          <li>In a talk in Spanish, now and then a sentence comes out in English.</li>
          <li>Takes 660 MB, and does not need a graphics card.</li>
        </ul></Tip></div>
    {@render status('parakeet')}
    <div class="choice"><label class="check"><input type="radio" value="cohere" bind:group={options.model} />
      <span>Cohere 2<span class="hint">For recordings in one language, above all in English.</span></span></label>
      <Tip about="Cohere 2"><strong>Cohere 2</strong>
        <ul>
          <li>Makes fewer mistakes in English. In Spanish they are about even.</li>
          <li>Where languages are mixed, it can leave sentences out. What it misses is listened to again, but not all is recovered.</li>
          <li>Does not say which words are doubtful: check what matters against the recording.</li>
          <li>Takes 1.4 GB. You can delete it when you finish.</li>
          <li>Uses the graphics card. Without a suitable one, it takes about twice as long.</li>
        </ul></Tip></div>
    {@render status('cohere')}
    {#if defaults?.models_size}
      <button type="button" class="link all" onclick={() => (removing = 'all')} disabled={busy}>Delete all the speech models ({fileSize(defaults.models_size)})…</button>
    {/if}
  </fieldset>
  <fieldset>
    <legend>Say who speaks</legend>
    <label class="check"><input type="radio" value="none" bind:group={options.speakers} />No</label>
    <div class="row"><label class="check"><input type="radio" value="count" bind:group={options.speakers} />This many people</label>
      <input type="number" min="1" max="20" bind:value={options.count} aria-label="How many people" aria-invalid={!valid} disabled={speakers !== 'count'} /></div>
    <label class="check"><input type="radio" value="auto" bind:group={options.speakers} />
      <span>Guess how many<span class="hint">Good with clear recordings, such as online meetings. It takes at least twice as long.</span></span></label>
  </fieldset>
  <label class="check"><input type="checkbox" bind:checked={options.subtitles} />Subtitles as well (.srt)</label>
  {#if tracks.length > 1}
    <label class="field"><span>Audio track</span>
      <select bind:value={options.track}>
        {#each tracks as sound, i (sound.index)}<option value={i + 1}>{i + 1}: {sound.codec}, {sound.channels} ch</option>{/each}
      </select>
    </label>
  {/if}
  <p class="hint">In English or Spanish. All the work is done on this computer, and an hour of speech takes several minutes.</p>
  {#if download}
    <p class="callout warn">What is missing is downloaded first ({fileSize(download)}), from Hugging Face.</p>
  {/if}
</section>

<section>
  <h2>Files</h2>
  <FileList bind:files bind:more={options.more} kind="recordings" />
  <label class="check"><input type="checkbox" bind:checked={options.overwrite} />
    <span>Replace existing results<span class="hint">Never those that you corrected.</span></span></label>
  <details open={Boolean(options.outputDir)}>
    <summary>Where the results go</summary>
  <div class="row">
    <button type="button" onclick={pickFolder}><Icon name="folder" /> Another folder…</button>
    {#if options.outputDir}<button type="button" class="quiet" onclick={() => (options.outputDir = null)}>Beside each file</button>{/if}
  </div>
  <p class="path">{options.outputDir ?? 'Beside each file.'}</p>
    <p class="hint">The text goes in <em>name</em>_transcript.md. The .json file that goes with it has the time of each word: it is what lets you follow and correct the text.</p>
  </details>
</section>

<section>
  <button type="button" class="link" onclick={pickTranscript}>Open another transcript…</button>
</section>

{#snippet status(which: SpeechModel)}
  {#if defaults}
    <ModelStatus name={NAMES[which]} state={defaults.models[which]} speakers={speakers !== 'none'} {busy}
      job={active.find((j) => j.tool === 'models' && j.title === NAMES[which])}
      onDownload={() => getModel(which)} onRemove={() => (removing = which)} />
  {/if}
{/snippet}

{#if removing && defaults}
  <Modal title={removing === 'all' ? 'Delete all the speech models?' : `Delete ${NAMES[removing]}?`} onClose={() => (removing = null)} onSubmit={removeModels}>
    <p>This frees {fileSize(removing === 'all' ? defaults.models_size : defaults.models[removing].size)}. Your transcripts stay.</p>
    <p class="hint">What you delete is downloaded again when you need it.</p>
    {#snippet buttons()}<button type="submit" class="danger solid">Delete</button>{/snippet}
  </Modal>
{/if}

<style>
  input[type="number"] { width: 4.5rem; }
  .choice { display: flex; align-items: start; justify-content: space-between; gap: var(--space-2); }
  .all, .all:hover:not(:disabled) { justify-self: start; font-size: var(--text-xs); color: var(--muted); }
</style>
