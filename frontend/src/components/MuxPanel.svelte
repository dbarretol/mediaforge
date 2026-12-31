<script lang="ts">
import { api, type MuxPlan } from '../api';
import { app } from '../state/app.svelte';
import { clock } from '../state/time';
import Icon from './Icon.svelte';
import PathBox from './PathBox.svelte';

let { hear = $bindable() }: { hear: 'new' | 'own' | 'both' } = $props();

const draft = $derived(app.draft);
let plan = $state.raw<MuxPlan | null>(null);
let problem = $state('');
let overwrite = $state(false);
let others = $state(false);

const body = $derived(
  app.video && app.audio
    ? {
        video: app.video.path,
        audio: app.audio.path,
        add: draft.add,
        offset: draft.offset,
        encode_audio: draft.encodeAudio,
        shortest: draft.shortest,
        container: draft.container,
      }
    : null,
);

// Ask for the plan again at each change, and when a job ends, which can leave a new file.
const ended = $derived(app.jobs.filter((j) => j.state === 'done').length);
$effect(() => {
  void ended;
  const asked = body;
  if (!asked) {
    plan = null;
    problem = '';
    return;
  }
  let current = true;
  const timer = setTimeout(async () => {
    try {
      const made = await api.muxPlan(asked);
      if (!current) return;
      plan = made;
      problem = '';
    } catch (error) {
      if (!current) return;
      plan = null;
      problem = (error as Error).message;
    }
  }, 200);
  return () => {
    current = false;
    clearTimeout(timer);
  };
});

const ready = $derived(plan !== null && (!plan.exists || overwrite));
$effect(() => {
  const asked = body;
  return app.offer({
    label: 'Make the new video',
    run: ready && asked ? () => app.run('mux', { ...asked, overwrite }) : null,
    why: !asked
      ? 'Choose the new audio first.'
      : plan?.exists && !overwrite
        ? 'Already made. To repeat it, let it be replaced.'
        : undefined,
  });
});
// What is not the usual, or what a problem may ask to change, is never out of sight.
$effect(() => {
  if (problem || draft.shortest || draft.encodeAudio || draft.container) others = true;
});

const NUDGES = [-100, -10, 10, 100];
const milliseconds = $derived(Math.round(draft.offset * 1000));

function setOffset(ms: number) {
  if (Number.isFinite(ms)) app.change({ offset: Math.round(ms) / 1000 });
}

async function pick() {
  await app.attempt(async () => {
    const [path] = await api.pick('sound');
    if (path) await app.openAudio(path);
  });
}
</script>

<section>
  <h2>New audio</h2>
  {#if app.audio}
    <p class="file">
      <span title={app.audio.path}>{app.audio.name}</span>
      <button type="button" class="icon quiet" onclick={() => app.change({ audio: null })} aria-label="Remove the new audio" title="Remove"><Icon name="close" size={16} /></button>
    </p>
    <p class="hint">{app.audio.sounds[0].codec}, {clock(app.audio.sounds[0].duration, 0)}. The video lasts {clock(app.video?.duration ?? 0, 0)}.</p>
  {:else}
    <button type="button" onclick={pick}><Icon name="folder" /> Choose the audio…</button>
    <PathBox label="Or paste its path" onPath={(path) => app.attempt(() => app.openAudio(path))} />
  {/if}
</section>

{#if app.audio}
  <section>
    <h2>Offset</h2>
    <div class="row">
      <input id="offset" type="number" step="10" value={milliseconds} onchange={(e) => setOffset(e.currentTarget.valueAsNumber)} />
      <label for="offset" class="muted">ms</label>
    </div>
    <div class="row">
      {#each NUDGES as ms (ms)}
        <button type="button" onclick={() => setOffset(milliseconds + ms)}>{ms > 0 ? '+' : '−'}{Math.abs(ms)}</button>
      {/each}
      <button type="button" class="quiet" disabled={!milliseconds} onclick={() => setOffset(0)}>Zero</button>
    </div>
    <p class="hint">Play the video and listen. If the sound comes before the picture, raise it; if it comes after, lower it. Keys: <kbd>[</kbd> <kbd>]</kbd></p>
    <fieldset>
      <legend>Hear</legend>
      <div class="row">
        {#each [['new', 'New'], ['own', 'Video’s own'], ['both', 'Both']] as [value, name] (value)}
          <label class="check"><input type="radio" name="hear" {value} bind:group={hear} disabled={value !== 'new' && !app.video?.sounds.length} />{name}</label>
        {/each}
      </div>
    </fieldset>
  </section>

  <section>
    <h2>Result</h2>
    <label class="check"><input type="checkbox" checked={draft.add} onchange={(e) => app.change({ add: e.currentTarget.checked })} />
      <span>Keep the video’s own audio<span class="hint">The new one is added as a second track.</span></span></label>
    <details bind:open={others}>
    <summary>More options</summary>
    <label class="check"><input type="checkbox" checked={draft.shortest} onchange={(e) => app.change({ shortest: e.currentTarget.checked })} />End at the shorter one</label>
    <label class="check"><input type="checkbox" checked={draft.encodeAudio} onchange={(e) => app.change({ encodeAudio: e.currentTarget.checked })} />
      <span>Convert the audio<span class="hint">Only needed when it cannot be copied. The picture is always copied.</span></span></label>
    <label class="field"><span>File type</span>
      <select value={draft.container} onchange={(e) => app.change({ container: e.currentTarget.value })}>
        <option value="">Same as the video</option>
        {#each ['.mp4', '.mkv', '.mov', '.webm'] as type (type)}<option>{type}</option>{/each}
      </select>
    </label>
    </details>
    {#if problem}<p class="callout error" role="alert">{problem}</p>{/if}
    {#if plan}
      <p class="path">{plan.out}</p>
      {#if plan.notes.length}<ul class="hint">{#each plan.notes as note (note)}<li>{note}</li>{/each}</ul>{/if}
      {#if plan.exists}
        <label class="check callout warn"><input type="checkbox" bind:checked={overwrite} />Replace existing results</label>
      {/if}
    {/if}
  </section>
{/if}
