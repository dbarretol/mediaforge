<script lang="ts">
/** How loud a sound is along the song, and where it is now. A click goes there. */
import { app } from '../state/app.svelte';
import { shape } from '../state/waves';

let {
  values,
  top,
  length,
  on,
  waiting = false,
  tall = 1,
  onJump,
}: {
  values?: number[];
  /** What fills the height: the same for all those that are compared. */
  top: number;
  length: number;
  /** Whether it is heard. */
  on: boolean;
  /** Whether it says that the waves are on their way. */
  waiting?: boolean;
  /** How much its height is stretched. */
  tall?: number;
  /** Before going to the moment of the click. */
  onJump?: () => void;
} = $props();

const path = $derived(values && shape(values, top));

function jump(e: MouseEvent & { currentTarget: HTMLElement }) {
  const { left, width } = e.currentTarget.getBoundingClientRect();
  onJump?.();
  app.player?.seek((length * (e.clientX - left)) / width);
  app.player?.play();
}
</script>

<!-- svelte-ignore a11y_click_events_have_key_events (the position below and the arrows do it) -->
<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class={['wave', { on }]} onclick={jump}>
  {#if values}
    <svg viewBox="0 0 {values.length} 2" preserveAspectRatio="none" aria-hidden="true"><path d={path} style:transform="scaleY({tall})" /></svg>
  {:else if waiting}<span class="muted">Drawing the waves…</span>{/if}
  <span class="cursor" style:left="{(100 * app.moment) / length}%"></span>
</div>

<style>
  /* The thumb of the position below is 16 px wide: its middle starts 8 px later. */
  .wave { position: relative; display: grid; align-items: center; margin: 0 8px; border-radius: var(--radius); background: var(--surface); cursor: pointer; }
  .muted { padding: 0 var(--space-3); }
  svg { position: absolute; inset: 0; width: 100%; height: 100%; overflow: hidden; }
  path { fill: var(--accent-soft); transform-origin: 0 1px; }
  .on path { fill: var(--accent); }
  .cursor { position: absolute; top: 0; bottom: 0; width: 2px; translate: -1px; background: var(--muted); pointer-events: none; }
  .on .cursor { background: var(--danger); }
</style>
