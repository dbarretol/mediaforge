<script lang="ts">
/** The results, at hand from every screen. The button says how the work goes, and what ended. */
import { app } from '../state/app.svelte';
import JobsPanel from './JobsPanel.svelte';

let box: HTMLElement;
let open = $state(false);
/** The jobs that ended and were seen; null until the page knows which were there before. */
let seen = $state.raw<number[] | null>(null);

const active = $derived(app.results.filter((j) => j.state === 'waiting' || j.state === 'working'));
const working = $derived(active.find((j) => j.state === 'working'));
const ended = $derived(app.results.filter((j) => j.state === 'done' || j.state === 'failed'));
const fresh = $derived(seen ? ended.filter((j) => !seen?.includes(j.id)) : []);
const failed = $derived(fresh.filter((j) => j.state === 'failed').length);

$effect(() => {
  if (app.ready && (open || !seen)) seen = ended.map((j) => j.id);
});
// What was just asked for is shown at once.
$effect(() => {
  if (app.launched && !box.matches(':popover-open')) box.showPopover();
});

const label = $derived.by(() => {
  if (working) return `Working, ${Math.round(100 * working.progress)}%`;
  if (active.length) return 'Waiting';
  if (failed) return `${failed} failed`;
  return fresh.length ? `${fresh.length} ready` : 'Results';
});
</script>

{#if app.results.length}
  <button type="button" class={{ failed: failed && !active.length, fresh: fresh.length && !failed && !active.length }}
    popovertarget="results" aria-expanded={open} title="Results">{label}</button>
{/if}
<span class="visually-hidden" role="status">{fresh.length && !active.length ? `Results: ${label}` : ''}</span>
<div id="results" class="panel" popover="auto" bind:this={box} ontoggle={(e) => (open = e.newState === 'open')}>
  <JobsPanel />
</div>

<style>
  button { font-variant-numeric: tabular-nums; }
  .fresh { border-color: var(--ok); background: var(--ok-bg); color: var(--ok); }
  .failed { border-color: var(--danger); background: var(--danger-bg); color: var(--danger-strong); }
  div { position: fixed; inset: 3.5rem 0.75rem auto auto; width: min(26rem, calc(100vw - 1.5rem)); max-height: calc(100dvh - 5rem); margin: 0; padding: 0; overflow-y: auto; overscroll-behavior: contain; border: 1px solid var(--line); border-radius: var(--radius-lg); background: var(--surface); color: var(--ink); box-shadow: var(--float-shadow); }
</style>
