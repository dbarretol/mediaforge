<script lang="ts">
/** The step between opening a video and working on it: what to do with it. */
import { onMount } from 'svelte';
import type { Tool } from '../api';
import { app } from '../state/app.svelte';
import { GROUPS, toolsFor } from '../state/tools';
import Icon from './Icon.svelte';
import ToolPicture from './ToolPicture.svelte';

let transcribed = $state(false);

onMount(async () => {
  // One that cannot be read is explained in Transcribe.
  transcribed = Boolean(await app.findTranscript().catch(() => null));
});

const usable = $derived(toolsFor(app.video));
const groups = $derived(
  GROUPS.map(({ title, tools }) => ({
    title,
    tools: tools.filter((tool) => usable.includes(tool)),
  })).filter(({ tools }) => tools.length),
);

const some = (count: number, thing: string) => `${count} ${thing}${count > 1 ? 's' : ''}`;

/** What was left half done, or what to know before going in. */
function note(tool: Tool): string {
  const { cuts, moments, audio } = app.draft;
  if (tool === 'mux' && audio) return 'Audio chosen';
  if (tool === 'split' && cuts.length) return `${some(cuts.length, 'cut')} marked`;
  if (tool === 'snapshots' && moments.length) return `${some(moments.length, 'moment')} marked`;
  if ((tool === 'transcribe' || tool === 'stems') && !app.video?.sounds.length)
    return 'No audio in this video';
  return '';
}
</script>

<main>
  <h1>What do you want to do with this {app.video?.picture ? 'video' : 'recording'}?</h1>
  {#if transcribed}
    <div class="ready">
      <Icon name="check" />
      <span>It already has a transcript.</span>
      <button type="button" onclick={() => app.attempt(() => app.openReview())}>Read or correct it</button>
    </div>
  {/if}
  {#each groups as group (group.title)}
    <section>
      <h2>{group.title}</h2>
      <ul>
        {#each group.tools as { id, name, goal } (id)}
          <li><button type="button" onclick={() => (app.tool = id)}>
            <ToolPicture tool={id} />
            <span class="words"><strong>{name}</strong><span class="goal">{goal}</span></span>
            {#if note(id)}<span class="note">{note(id)}</span>{/if}
          </button></li>
        {/each}
      </ul>
    </section>
  {/each}
</main>

<style>
  main { display: grid; gap: var(--space-4); width: min(56rem, 100% - 2rem); margin: clamp(1rem, 6vh, 4rem) auto 2rem; }
  h1 { margin-bottom: var(--space-2); font-size: var(--text-lg); }
  section { display: grid; grid-template-columns: 11rem minmax(0, 1fr); gap: var(--space-4); padding-top: var(--space-3); border-top: 1px solid var(--line); }
  h2 { padding-top: var(--space-3); font-size: var(--text-sm); color: var(--muted); }
  ul { display: grid; gap: var(--space-1); margin: 0; padding: 0; list-style: none; }
  li button { justify-content: start; gap: var(--space-4); width: 100%; padding: var(--space-2) var(--space-3); border-color: transparent; background: none; text-align: left; font-weight: 400; }
  li button:hover:not(:disabled) { border-color: var(--accent-soft); background: var(--accent-bg); }
  .words { display: grid; flex: 1; min-width: 0; }
  strong { font-size: var(--text-md); }
  .goal { color: var(--muted); }
  .note { flex: none; color: var(--accent-strong); font-weight: 600; }
  .ready { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2); padding: var(--space-2) var(--space-3); border-radius: var(--radius); background: var(--ok-bg); color: var(--ok); font-size: var(--text-sm); }
  @media (max-width: 50rem) {
    section { grid-template-columns: 1fr; gap: var(--space-1); }
    h2 { padding-top: 0; }
    li button { flex-wrap: wrap; padding-inline: 0; }
    .words { flex-basis: 12rem; }
  }
</style>
