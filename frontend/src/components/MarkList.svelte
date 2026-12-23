<script lang="ts">
/** The marked moments, to go to them, correct them or take them away. */
import { app } from '../state/app.svelte';
import { withMark } from '../state/marks';
import { clock, parseClock } from '../state/time';
import Icon from './Icon.svelte';

let { button, empty }: { button: string; empty: string } = $props();

function edit(before: number, input: HTMLInputElement) {
  const after = parseClock(input.value);
  if (after === null) input.value = clock(before);
  else
    app.setMarks(
      withMark(
        app.marks.filter((m) => m !== before),
        after,
      ),
    );
}
</script>

<button type="button" onclick={() => app.mark()}><Icon name="mark" /> {button} <kbd>M</kbd></button>
{#if app.marks.length}
  <ol>
    {#each app.marks as mark (mark)}
      <li>
        <input type="text" value={clock(mark)} onchange={(e) => edit(mark, e.currentTarget)} aria-label="Time" spellcheck="false" />
        <button type="button" class="quiet" onclick={() => app.player?.seek(mark)}>Go</button>
        <button type="button" class="icon quiet" onclick={() => app.setMarks(app.marks.filter((m) => m !== mark))} aria-label="Remove {clock(mark)}" title="Remove"><Icon name="trash" size={16} /></button>
      </li>
    {/each}
  </ol>
{:else}
  <p class="hint">{empty}</p>
{/if}

<style>
  ol { display: grid; gap: var(--space-1); margin: 0; padding-left: 1.6rem; font-size: var(--text-sm); }
  li input { width: 7.5rem; }
  li button { vertical-align: middle; }
  button.icon { display: inline-flex; }
</style>
