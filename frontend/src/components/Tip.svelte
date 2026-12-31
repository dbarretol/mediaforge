<script lang="ts">
/** An “i” that shows more about what is beside it: with the mouse over it, with the keyboard on
 * it, or with a click or a touch, which keep it open. Esc closes it. */
import type { Snippet } from 'svelte';
import Icon from './Icon.svelte';

let { about, children }: { about: string; children: Snippet } = $props();

const id = $props.id();
const GAP = 6;
let button: HTMLButtonElement;
let box: HTMLElement;
let open = $state(false);
let kept = false;

function show() {
  if (open) return;
  box.showPopover(); // above everything: the panel scrolls and would cut it
  open = true;
  const at = button.getBoundingClientRect();
  const { width, height } = box.getBoundingClientRect();
  const below = at.bottom + GAP;
  const fits = below + height <= innerHeight - GAP;
  box.style.left = `${Math.max(GAP, Math.min(at.left, innerWidth - width - GAP))}px`;
  box.style.top = `${fits ? below : Math.max(GAP, at.top - height - GAP)}px`;
}

function hide() {
  if (!open) return;
  box.hidePopover();
  open = kept = false;
}

function leave(e: PointerEvent) {
  const to = e.relatedTarget;
  if (!kept && !(to instanceof Node && (box.contains(to) || button.contains(to)))) hide();
}

function press() {
  if (kept) return hide();
  show();
  kept = true;
}

function key(e: KeyboardEvent) {
  if (e.key !== 'Escape' || !open) return;
  e.stopPropagation();
  hide();
}
</script>

<svelte:window onscrollcapture={hide} onresize={hide} />

<button type="button" class="icon quiet" bind:this={button} aria-label="About {about}" aria-describedby={id} aria-expanded={open}
  onclick={press} onfocus={(e) => e.currentTarget.matches(':focus-visible') && show()} onblur={hide} onkeydown={key}
  onpointerenter={(e) => e.pointerType === 'mouse' && show()} onpointerleave={leave}><Icon name="info" size={16} /></button>
<div {id} role="tooltip" popover="manual" bind:this={box} onpointerleave={leave}>{@render children()}</div>

<style>
  button { width: 1.5rem; min-height: 1.5rem; color: var(--muted); }
  div { position: fixed; inset: auto; width: min(21rem, calc(100vw - 1rem)); margin: 0; padding: var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-lg); background: var(--surface); color: var(--ink); box-shadow: var(--float-shadow); font-size: var(--text-sm); }
  div :global(ul) { display: grid; gap: var(--space-1); margin: var(--space-1) 0 0; padding-left: 1.1rem; }
</style>
