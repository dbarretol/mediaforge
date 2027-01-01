<script lang="ts">
import { app } from '../state/app.svelte';
import Modal from './Modal.svelte';

const ROWS: [string, [keys: string[], what: string][]][] = [
  [
    'Player',
    [
      [['Space'], 'Play or pause'],
      [['←', '→'], 'Back or forward 5 seconds; with Shift, 1 second'],
      [[',', '.'], 'Previous or next picture'],
      [['Home', 'End'], 'Start or end'],
    ],
  ],
  [
    'Marks, in Split and Snapshots',
    [
      [['M'], 'Mark the picture on the screen'],
      [['N', 'Shift+N'], 'Next or previous mark'],
      [['Del'], 'Remove the mark of the picture on the screen'],
    ],
  ],
  [
    'Mux',
    [
      [['[', ']'], 'Lower or raise the offset by 10 ms'],
      [['{', '}'], 'By 100 ms'],
    ],
  ],
  [
    'Transcript',
    [
      [['E'], 'Correct the paragraph that is heard'],
      [['Ctrl+Enter', 'Esc'], 'While correcting: accept, or leave it as it was'],
      [['Ctrl+Space'], 'Play or pause, also while correcting'],
    ],
  ],
  [
    'Cutout, while drawing',
    [
      [['Ctrl+Z'], 'Remove the last outline'],
      [['Esc'], 'Stop drawing'],
    ],
  ],
  [
    'File',
    [
      [['Ctrl+O'], 'Open a video, a recording, a picture or a text'],
      [['Ctrl+S'], 'In Split, save the list of cuts. The rest is always saved'],
      [['Ctrl+G'], 'Do what the main button says'],
      [['Ctrl+Z', 'Ctrl+Y'], 'Undo, redo'],
      [['?'], 'This list'],
    ],
  ],
];
</script>

<Modal title="Keys" onClose={() => (app.keysShown = false)}>
  {#each ROWS as [title, rows] (title)}
    <section>
      <h3>{title}</h3>
      <dl>
        {#each rows as [keys, what] (what)}
          <dt>{#each keys as key (key)}<kbd>{key}</kbd>{/each}</dt>
          <dd>{what}</dd>
        {/each}
      </dl>
    </section>
  {/each}
</Modal>

<style>
  h3 { margin-bottom: var(--space-1); font-size: var(--text-sm); color: var(--muted); }
  dl { display: grid; grid-template-columns: 9.5rem 1fr; gap: var(--space-1) var(--space-3); margin: 0; font-size: var(--text-sm); }
  dt { display: flex; align-items: center; gap: var(--space-1); }
  dd { margin: 0; }
</style>
