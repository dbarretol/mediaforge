<script lang="ts">
/** What each tool does to a video, drawn as on the timeline: cuts and marks are red there too. */
import type { Tool } from '../api';

let { tool }: { tool: Tool } = $props();

const WAVE = [5, 11, 7, 15, 9, 4, 12, 16, 8, 13, 6, 10, 15, 7, 4];
const mark = (x: number, y: number) => `M${x} ${y}l4 4v5h-8v-5Z`;
</script>

<svg viewBox="0 0 96 48" width="96" height="48" aria-hidden="true" focusable="false">
  {#if tool === 'mux'}
    <rect class="soft" x="4" y="5" width="88" height="15" rx="2" />
    {#each WAVE as height, i (i)}<rect class="full" x={10 + i * 5.4} y={34 - height / 2} width="3" {height} rx="1.5" />{/each}
  {:else if tool === 'split'}
    <rect class="soft" x="4" y="9" width="24" height="19" rx="2" />
    <rect class="soft" x="34" y="9" width="34" height="19" rx="2" />
    <rect class="soft" x="74" y="9" width="18" height="19" rx="2" />
    <path class="cut" d="{mark(31, 32)}{mark(71, 32)}" />
  {:else if tool === 'sheet'}
    {#each [0, 1, 2] as row (row)}{#each [0, 1, 2, 3] as column (column)}
      <rect class={(row + column) % 3 ? 'soft' : 'full'} x={17 + column * 16} y={4 + row * 14} width="14" height="12" rx="1.5" />
    {/each}{/each}
  {:else if tool === 'snapshots'}
    {#each [6, 37, 68] as x (x)}<rect class="full" {x} y="5" width="22" height="15" rx="2" />{/each}
    <rect class="soft" x="4" y="26" width="88" height="5" rx="2" />
    <path class="cut" d="{mark(17, 33)}{mark(48, 33)}{mark(79, 33)}" />
  {:else if tool === 'transcribe'}
    {#each WAVE as height, i (i)}<rect class="full" x={10 + i * 5.4} y={13 - height / 2} width="3" {height} rx="1.5" />{/each}
    <path class="text" d="M8 29h34M50 29h38M8 36h52M68 36h14M8 43h40" />
  {:else if tool === 'stems'}
    {#each WAVE as height, i (i)}
      <rect class="full" x={10 + i * 5.4} y={12 - height / 2} width="3" {height} rx="1.5" />
      <rect class="soft" x={10 + i * 5.4} y={36 - WAVE[14 - i] / 2} width="3" height={WAVE[14 - i]} rx="1.5" />
    {/each}
  {:else}
    <rect class="soft" x="4" y="6" width="88" height="15" rx="2" />
    <rect class="full" x="4" y="28" width="20" height="15" rx="2" />
  {/if}
</svg>

<style>
  svg { flex: none; display: block; }
  .soft { fill: var(--accent-soft); }
  .full { fill: var(--accent); }
  .cut { fill: var(--danger); }
  .text { stroke: var(--muted); stroke-width: 2.5; stroke-linecap: round; }
</style>
