<script lang="ts">
import { api, type Defaults } from '../api';
import { app } from '../state/app.svelte';
import { fileSize } from '../state/time';
import FileList from './FileList.svelte';

let files = $state.raw<string[]>([]);
let speakers = $state<'none' | 'count' | 'auto'>('none');
let count = $state(2);
let subtitles = $state(false);
let track = $state(1);
let overwrite = $state(false);
let defaults = $state.raw<Defaults | null>(null);

const tracks = $derived(files.length === 1 ? (app.video?.sounds ?? []) : []);
const silent = $derived(files.length === 1 && !app.video?.sounds.length);
const people = $derived(speakers === 'none' ? null : speakers === 'auto' ? 'auto' : count);
const valid = $derived(
  speakers !== 'count' || (Number.isInteger(count) && count >= 1 && count <= 20),
);

// Again when a job ends: by then the models may be here.
const ended = $derived(
  app.jobs.filter((j) => j.tool === 'transcribe' && j.state === 'done').length,
);
$effect(() => {
  void ended;
  void app.attempt(async () => {
    defaults = await api.defaults();
  });
});
const download = $derived(
  defaults && (speakers === 'none' ? defaults.to_download : defaults.to_download_speakers),
);

$effect(() => {
  const body = {
    videos: files,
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
</section>

<section>
  <h2>Files</h2>
  <FileList bind:files sounds />
  <label class="check"><input type="checkbox" bind:checked={overwrite} />Replace existing results</label>
</section>

<style>
  input[type="number"] { width: 4.5rem; }
</style>
