<script lang="ts">
import { api, type Defaults, type SpeakModel, type SpeakPlan, type Voice } from '../api';
import { app } from '../state/app.svelte';
import type { Script } from '../state/script.svelte';
import { clock, fileSize } from '../state/time';
import { isBlank } from '../state/turns';
import Icon from './Icon.svelte';
import Modal from './Modal.svelte';
import ModelStatus from './ModelStatus.svelte';
import Tip from './Tip.svelte';

let { script }: { script: Script } = $props();

const NAMES: Record<SpeakModel, string> = { piper: 'Piper', kokoro: 'Kokoro' };
const WAIT = 300;

const options = app.options.speak;
let defaults = $state.raw<Defaults | null>(null);
/** A long text, until the person says whether to go on. */
let asking = $state.raw<{ model: SpeakModel; plan: SpeakPlan } | null>(null);
let removing = $state<SpeakModel | null>(null);
let list = $state('');
let saved = $state('');
/** Changes when the list of pronunciations is saved, as the length may not be the same. */
let lists = $state(0);

// Again when a job ends: by then the voice may be here.
const ended = $derived(
  app.jobs.filter(
    (j) =>
      ['speak', 'dialogue', 'models'].includes(j.tool) && !['waiting', 'working'].includes(j.state),
  ).length,
);
$effect(() => {
  void ended;
  void app.attempt(look);
});
async function look() {
  defaults = await api.defaults();
}
$effect(() => {
  void app.attempt(async () => {
    list = saved = (await api.pronunciations()).text;
  });
});

function planner(): () => Promise<SpeakPlan> {
  const { talking, text, said } = script;
  const { pause } = options;
  return () => (talking ? api.dialoguePlan(said, pause) : api.speakPlan(text));
}

// How long it takes, a moment after the last key.
$effect(() => {
  // Read here, and not inside the timer, so that a change of any of them starts this again.
  const ask = planner();
  void lists;
  if (!defaults?.can_speak) return;
  let old = false;
  const timer = setTimeout(
    () =>
      app.attempt(async () => {
        const plan = await ask();
        if (!old) app.plan = plan;
      }),
    WAIT,
  );
  return () => {
    old = true;
    clearTimeout(timer);
  };
});
$effect(() => () => {
  app.plan = null;
});

const active = $derived(app.jobs.filter((j) => ['waiting', 'working'].includes(j.state)));
const busy = $derived(active.some((j) => ['models', 'speak', 'dialogue'].includes(j.tool)));
/** Those that are used. Kokoro has both in the same files, so it counts once. */
const voicesOf = (model: SpeakModel): Voice[] =>
  script.talking && model === 'piper' ? ['man', 'woman'] : [options.voice];
const onDisk = (model: SpeakModel) => {
  const all = voicesOf(model).map((voice) => defaults?.voices[model][voice]);
  const sum = (what: 'to_download' | 'size') => all.reduce((n, one) => n + (one?.[what] ?? 0), 0);
  return { to_download: sum('to_download'), size: sum('size') };
};
const mouth = $derived(onDisk(options.model).to_download);
const ears = $derived(options.listen ? (defaults?.models.parakeet.to_download ?? 0) : 0);
const home = $derived(script.file?.folder ?? defaults?.speech_dir);

/** The last one, which may not be good enough. */
const tool = $derived(script.talking ? 'dialogue' : 'speak');
const last = $derived(app.jobs.findLast((j) => j.tool === tool && j.state === 'done'));

const body = $derived({
  ...(script.talking
    ? { turns: script.said, pause: options.pause }
    : { text: script.text, voice: options.voice }),
  file: script.file?.path ?? null,
  model: options.model,
  format: options.format,
  listen: options.listen,
  output_dir: options.outputDir,
  overwrite: options.overwrite,
});

const start = (model: SpeakModel) => app.run(tool, { ...body, model });

/** Asked again here, as the last keys may not be in the plan on the screen. */
async function read(model: SpeakModel) {
  await app.attempt(async () => {
    const plan = await planner()();
    if (plan.long) asking = { model, plan };
    else await start(model);
  });
}

function goOn() {
  const model = asking?.model;
  asking = null;
  if (model) void start(model);
}

function withKokoro() {
  options.model = 'kokoro';
  void read('kokoro');
}

async function getModel(which: SpeakModel) {
  await app.attempt(async () => {
    for (const voice of voicesOf(which)) {
      if (defaults?.voices[which][voice].to_download) await api.downloadVoice(which, voice);
    }
    await app.refresh();
  });
}

async function removeModel() {
  const which = removing;
  removing = null;
  if (!which) return;
  await app.attempt(async () => {
    let [size, freed] = [0, 0];
    for (const voice of voicesOf(which)) {
      const one = await api.removeVoice(which, voice);
      size += one.size;
      freed += one.freed;
    }
    const rest = freed < size ? ` Another copy still uses ${fileSize(size - freed)}.` : '';
    app.say(`${NAMES[which]} deleted. Space freed: ${fileSize(freed)}.${rest}`);
  });
  await app.attempt(look);
}

async function saveList() {
  await app.attempt(async () => {
    await api.savePronunciations(list);
    saved = list;
    lists += 1;
    app.say('Your pronunciations are saved. They are used from now on.');
  });
}

async function pickFolder() {
  await app.attempt(async () => {
    const [folder] = await api.pick('folder');
    if (folder) options.outputDir = folder;
  });
}

const missing = $derived.by(() => {
  if (defaults && !defaults.can_speak) return 'The part that speaks is not installed.';
  if (script.talking && script.plain !== null && script.wrong)
    return script.wrong.endsWith('…') ? script.wrong : 'The script is not right yet.';
  if (script.talking && isBlank(script.turns)) return 'Write what one of them says.';
  if (!script.talking && !script.text.trim()) return 'Write or paste a text.';
  if (script.talking && !(options.pause >= 0 && options.pause <= 2))
    return 'The pause goes from 0 to 2 seconds.';
  return undefined;
});

$effect(() => {
  const { model } = options;
  return app.offer({
    label:
      mouth || ears
        ? 'Download and read aloud'
        : script.talking
          ? 'Make the conversation'
          : 'Read it aloud',
    run: defaults && !missing ? () => void read(model) : null,
    why: missing,
  });
});
</script>

{#if defaults && !defaults.can_speak}
  <section>
    <h2>Not installed yet</h2>
    <p class="callout warn">Reading aloud uses a part that is installed only if you ask for it, as its license is the GPL.</p>
    <p class="hint">In a clone of the repository, close mediaforge and run:</p>
    <code>uv sync --extra speak</code>
    <p class="hint">If you installed mediaforge, repeat the command of the release with <code>"mediaforge[speak] @ URL"</code> instead of the URL.</p>
  </section>
{/if}

{#if last?.speech?.model === 'piper' && options.model === 'piper' && !missing}
  <section>
    <h2>Not convinced by the voice?</h2>
    <p class="hint">Kokoro sounds more natural, and more neutral. It takes about 10 times longer: half a minute for each minute of sound.
      {#if onDisk('kokoro').to_download}It is downloaded first ({fileSize(onDisk('kokoro').to_download)}).{/if}
      This result stays, and you can compare them.</p>
    <button type="button" onclick={withKokoro} disabled={busy}>Try with Kokoro</button>
  </section>
{/if}

<section>
  <h2>Voice</h2>
  {#if script.talking}
  <p class="hint">A man and a woman, equally loud. Each turn says which one.</p>
  <label class="field"><span>Pause between turns, in seconds</span>
    <input type="number" min="0" max="2" step="0.1" bind:value={options.pause} /></label>
  {:else}
  <fieldset>
    <legend class="visually-hidden">Voice</legend>
    <div class="row who">
      <label class="check"><input type="radio" value="man" bind:group={options.voice} />Man</label>
      <label class="check"><input type="radio" value="woman" bind:group={options.voice} />Woman</label>
    </div>
  </fieldset>
  {/if}
  <fieldset>
    <legend>Model</legend>
    <div class="choice"><label class="check"><input type="radio" value="piper" bind:group={options.model} />
      <span>Piper<span class="hint">The usual one: clear, and very quick.</span></span></label>
      <Tip about="Piper"><strong>Piper</strong>
        <ul>
          <li>Takes about 3 seconds for each minute of sound.</li>
          <li>Has a very light accent of Spain.</li>
          <li>Needs about 400 MB of memory, and 63 MB of disk for the man or 77 for the woman.</li>
        </ul></Tip></div>
    {@render status('piper')}
    <div class="choice"><label class="check"><input type="radio" value="kokoro" bind:group={options.model} />
      <span>Kokoro<span class="hint">More natural and neutral. Slower.</span></span></label>
      <Tip about="Kokoro"><strong>Kokoro</strong>
        <ul>
          <li>Takes about 30 seconds for each minute of sound.</li>
          <li>Sounds more natural, with a more neutral accent.</li>
          <li>Needs up to 1 GB of memory, and 327 MB of disk, with both voices.</li>
        </ul></Tip></div>
    {@render status('kokoro')}
  </fieldset>
  <p class="hint">The voices are made by a computer: say so when someone could take it for a person. All the work is done on this computer.</p>
  <label class="check"><input type="checkbox" bind:checked={options.listen} />
    <span>Look for missing words<span class="hint">Transcribes the result and compares it with the text. It takes longer.</span></span></label>
  {#if mouth || ears}
    <p class="callout warn">What is missing is downloaded first ({fileSize(mouth + ears)}), from Hugging Face.</p>
  {/if}
</section>

<section>
  <h2>How it is said</h2>
  <p class="hint">Dates, times, prices and other figures are said in words. {script.talking ? '' : 'An empty line is a pause.'}</p>
  <details>
    <summary>Words that it says wrong</summary>
    <label class="field"><span>One in each line: the word, = and how it sounds</span>
      <textarea rows="5" bind:value={list} spellcheck="false" placeholder="OTI = oficina de tecnología"></textarea></label>
    <button type="button" onclick={saveList} disabled={list === saved}>Save the list</button>
    <p class="hint">It is used for every text, also from the command line.</p>
  </details>
  {#if app.plan?.said.length}
    <details>
      <summary>What the voice reads</summary>
      <div class="said" lang="es">{#each app.plan.said as one, i (i)}<p>{one}</p>{/each}</div>
    </details>
  {/if}
</section>

<section>
  <h2>Result</h2>
  <fieldset>
    <legend>Save as</legend>
    <label class="check"><input type="radio" value="wav" bind:group={options.format} />
      <span>WAV<span class="hint">Loses nothing. For editing it later.</span></span></label>
    <label class="check"><input type="radio" value="m4a" bind:group={options.format} />
      <span>M4A<span class="hint">Several times smaller. For sending it.</span></span></label>
  </fieldset>
  <label class="check"><input type="checkbox" bind:checked={options.overwrite} />
    <span>Replace existing results<span class="hint">Otherwise, a new one gets a number: _2, _3…</span></span></label>
  <details open={Boolean(options.outputDir)}>
    <summary>Where the results go</summary>
    <div class="row">
      <button type="button" onclick={pickFolder}><Icon name="folder" /> Another folder…</button>
      {#if options.outputDir}<button type="button" class="quiet" onclick={() => (options.outputDir = null)}>The usual one</button>{/if}
    </div>
    <p class="path">{options.outputDir ?? home}</p>
  </details>
</section>

{#snippet status(which: SpeakModel)}
  {#if defaults}
    <ModelStatus name={NAMES[which]} state={onDisk(which)} {busy}
      job={active.find((j) => j.tool === 'models' && j.title === NAMES[which])}
      onDownload={() => getModel(which)} onRemove={() => (removing = which)} />
  {/if}
{/snippet}

{#if asking}
  <Modal title="Read this long text?" onClose={() => (asking = null)} onSubmit={goOn}>
    <p>It is about {clock(asking.plan.seconds, 0)} of speech. {NAMES[asking.model]} may take about {clock(asking.plan.work[asking.model], 0)} to make it, or more if this computer is slow or busy{options.listen ? ', and looking for missing words takes longer' : ''}.</p>
    <p class="hint">You can go on with other things meanwhile, or stop it in Results.</p>
    {#snippet buttons()}<button type="submit" class="primary">Read it aloud</button>{/snippet}
  </Modal>
{/if}

{#if removing && defaults}
  <Modal title="Delete {NAMES[removing]}{removing === 'kokoro' ? '' : script.talking ? ', both voices' : `, voice of the ${options.voice}`}?" onClose={() => (removing = null)} onSubmit={removeModel}>
    <p>This frees {fileSize(onDisk(removing).size)}. What you made with it stays.</p>
    <p class="hint">It is downloaded again when you need it.</p>
    {#snippet buttons()}<button type="submit" class="danger solid">Delete</button>{/snippet}
  </Modal>
{/if}

<style>
  .who { gap: var(--space-4); }
  .choice { display: flex; align-items: start; justify-content: space-between; gap: var(--space-2); }
  textarea { width: 100%; padding: var(--space-2); resize: vertical; font: inherit; font-size: var(--text-sm); color: var(--ink); border: 1px solid var(--line); border-radius: var(--radius); background: var(--surface); }
  code { padding: 0.1rem 0.3rem; border-radius: var(--radius); background: var(--sunken); font-size: var(--text-xs); overflow-wrap: anywhere; }
  .said { display: grid; gap: var(--space-2); max-height: 14rem; overflow-y: auto; font-size: var(--text-sm); }
</style>
