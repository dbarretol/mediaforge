<script lang="ts">
/** A box to paste a path. */
let { label, onPath }: { label: string; onPath: (path: string) => void } = $props();
let text = $state('');

function submit(e: SubmitEvent) {
  e.preventDefault();
  if (text.trim()) onPath(text);
}
</script>

<form onsubmit={submit}>
  <label class="field"><span>{label}</span>
    <span class="line">
      <input type="text" bind:value={text} spellcheck="false" autocomplete="off" />
      <button type="submit" disabled={!text.trim()}>Open</button>
    </span>
  </label>
</form>

<style>
  .line { display: flex; gap: var(--space-2); }
  input { flex: 1; min-width: 0; }
</style>
