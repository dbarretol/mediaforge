<script lang="ts">
/** A dialog shown while it is mounted. Esc calls `onClose`. Without `buttons` it only shows
 * something: its one button closes it. */
import { onMount, type Snippet } from 'svelte';

let {
  title,
  onClose,
  children,
  buttons,
  onSubmit = onClose,
  cancel = buttons ? 'Cancel' : 'Close',
  wide = false,
}: {
  title: string;
  onClose: () => void;
  children: Snippet;
  buttons?: Snippet;
  onSubmit?: () => void;
  /** The button that closes it, or null for none: `buttons` then has one. */
  cancel?: string | null;
  wide?: boolean;
} = $props();

let dialog: HTMLDialogElement;
onMount(() => {
  dialog.showModal();
  // Otherwise a list that scrolls would take the focus, and Enter would do nothing.
  // What deletes never has it first: Enter pressed by habit must not lose anything.
  const first =
    dialog.querySelector<HTMLElement>('input:not([type=checkbox])') ??
    dialog.querySelector<HTMLElement>('button[type=submit]:not(.danger)') ??
    dialog.querySelector<HTMLElement>('.buttons button');
  first?.focus({ preventScroll: true }); // the title stays in sight
});

function submit(e: SubmitEvent) {
  e.preventDefault();
  onSubmit();
}

function dismiss(e: Event) {
  e.preventDefault();
  onClose();
}
</script>

<dialog bind:this={dialog} class={{ wide }} aria-labelledby="dialog-title" oncancel={dismiss}>
  <form onsubmit={submit}>
    <h2 id="dialog-title">{title}</h2>
    {@render children()}
    <div class="buttons">
      {#if cancel !== null}<button type="button" onclick={onClose}>{cancel}</button>{/if}
      {@render buttons?.()}
    </div>
  </form>
</dialog>

<style>
  dialog { width: min(32rem, calc(100vw - 2rem)); padding: 1.25rem; border: 0; border-radius: var(--radius-lg); background: var(--surface); color: var(--ink); box-shadow: var(--float-shadow); }
  dialog.wide { width: min(54rem, calc(100vw - 2rem)); }
  dialog::backdrop { background: var(--scrim); }
  form { display: grid; gap: var(--space-3); max-height: calc(100dvh - 4rem); overflow-y: auto; overscroll-behavior: contain; }
  h2 { font-size: var(--text-md); overflow-wrap: anywhere; }
  .buttons { display: flex; justify-content: end; gap: var(--space-2); }
</style>
