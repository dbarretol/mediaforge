<script lang="ts">
import type { Snippet } from 'svelte';
import Icon from './Icon.svelte';

let {
  tone = 'info',
  onDismiss,
  children,
}: { tone?: 'info' | 'warn' | 'error'; onDismiss?: () => void; children: Snippet } = $props();
</script>

<div class="notice {tone}" role={tone === 'error' ? 'alert' : 'status'}>
  <div class="body">{@render children()}</div>
  {#if onDismiss}
    <button type="button" class="icon quiet close" onclick={onDismiss} aria-label="Dismiss" title="Dismiss">
      <Icon name="close" size={16} />
    </button>
  {/if}
</div>

<style>
  .notice {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    padding: var(--space-1) var(--space-2) var(--space-1) var(--space-3);
    font-size: var(--text-sm);
    border-bottom: 1px solid var(--line);
    border-left: 4px solid transparent;
  }
  .body { flex: 1; padding: 0.3rem 0; }
  .info { background: var(--accent-bg); border-left-color: var(--accent); }
  .warn { background: var(--warn-bg); color: var(--warn); border-left-color: var(--warn-line); }
  .error { background: var(--danger-bg); color: var(--danger-strong); border-left-color: var(--danger); }
  .close { color: inherit; min-height: 1.75rem; width: 1.75rem; }
  .close:hover:not(:disabled) { background: rgb(255 255 255 / 0.5); }
</style>
