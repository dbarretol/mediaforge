<script lang="ts">
/** The text that is read aloud and, under it, how long it takes and what was made from it. */
import { api, baseName, type Job, speechUrl } from '../api';
import { app } from '../state/app.svelte';
import type { Script } from '../state/script.svelte';
import { clock } from '../state/time';
import TurnsEditor from './TurnsEditor.svelte';

let { script }: { script: Script } = $props();

const SHOWN = 4;
const made = $derived(
  app.jobs
    .filter((j) => ['speak', 'dialogue'].includes(j.tool) && j.state === 'done')
    .slice(-SHOWN)
    .reverse(),
);
const plan = $derived(app.plan);
$effect(() => script.keepTurns());

async function converse() {
  const note = await script.converse();
  if (note) app.say(note);
}

const wav = /\.wav$/;
/** Whether it can be made smaller, and was not yet. */
function canShrink(job: Job) {
  const [file] = job.outputs;
  return wav.test(file) && !app.jobs.some((j) => j.outputs[0] === file.replace(wav, '.m4a'));
}

async function shrink(job: Job) {
  await app.attempt(async () => {
    await api.asM4a(job.id);
    await app.refresh();
  });
}

/** One at a time, to compare them. */
function alone(e: Event) {
  for (const other of document.querySelectorAll('audio')) if (other !== e.target) other.pause();
}
</script>

<main>
  <fieldset>
    <legend class="visually-hidden">Who reads it</legend>
    <div class="row who">
      <label class="check"><input type="radio" name="who" checked={!script.talking} onchange={() => (script.talking = false)} />One voice</label>
      <label class="check"><input type="radio" name="who" checked={script.talking} onchange={converse} />Conversation</label>
    </div>
  </fieldset>
  {#if script.talking}
  <TurnsEditor {script} />
  {:else}
  <label for="script">Text in Spanish</label>
  <textarea id="script" lang="es" value={script.text} oninput={(e) => script.write(e.currentTarget.value)}
    placeholder="Escribe o pega aquí el texto…" aria-describedby="length"></textarea>
  {/if}
  <div class="row">
    <span id="length" class={['length', { long: plan?.long }]}>
      {#if plan}{plan.words} {plan.words === 1 ? 'word' : 'words'}, about {clock(plan.seconds, 0)}.{plan.long ? ' It is long: you will be asked before it starts.' : ''}{/if}
    </span>
    {#if script.edited && !script.talking}
      <span class="muted">Changed here. {script.file?.name} stays as it was.</span>
      <button type="button" class="link" onclick={() => script.restore()}>Go back to the file</button>
    {/if}
  </div>
  {#if made.length}
    <section aria-label="Listen">
      <h2>Listen</h2>
      <ul>
        {#each made as job (job.id)}
          <li>
            <span class="name" title={job.outputs[0]}>{baseName(job.outputs[0])}</span>
            <audio controls preload="metadata" src={speechUrl(job.id)} onplay={alone} aria-label={baseName(job.outputs[0])}></audio>
            <span class="row">
              {#if canShrink(job)}<button type="button" class="link" onclick={() => shrink(job)} title="Makes a copy, several times smaller. This one stays.">Save also as M4A</button>{/if}
              <button type="button" class="link" onclick={() => app.attempt(async () => { await api.reveal(job.outputs[0]); })}>Show in folder</button>
            </span>
          </li>
        {/each}
      </ul>
    </section>
  {/if}
</main>

<style>
  main { display: flex; flex-direction: column; gap: var(--space-2); min-width: 0; min-height: 0; padding: var(--space-4); overflow-y: auto; background: var(--canvas); }
  label { font-size: var(--text-sm); font-weight: 600; }
  .who { gap: var(--space-4); }
  textarea { flex: 1; min-height: 10rem; padding: var(--space-4); resize: none; font: inherit; font-size: var(--text-md); line-height: 1.6; color: var(--ink); border: 1px solid var(--line); border-radius: var(--radius); background: var(--surface); }
  .length { min-height: 1.25rem; font-size: var(--text-sm); font-variant-numeric: tabular-nums; }
  .long { color: var(--warn); font-weight: 600; }
  section { display: grid; gap: var(--space-2); padding: var(--space-3); border-radius: var(--radius-lg); background: var(--paper); }
  h2 { font-size: var(--text-md); }
  ul { display: grid; gap: var(--space-2); margin: 0; padding: 0; list-style: none; font-size: var(--text-sm); }
  li { display: grid; grid-template-columns: minmax(8rem, 1fr) minmax(12rem, 2fr) 14.5rem; align-items: center; gap: var(--space-3); }
  li .row { justify-content: end; }
  .name { overflow-wrap: anywhere; }
  audio { width: 100%; height: 2.25rem; }
  @media (max-width: 50rem) { li { grid-template-columns: 1fr; gap: var(--space-1); justify-items: start; } li .row { justify-content: start; } }
</style>
