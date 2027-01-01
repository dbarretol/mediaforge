<script lang="ts">
import { baseName } from '../api';
import { app } from '../state/app.svelte';
import Icon from './Icon.svelte';
import PathBox from './PathBox.svelte';

const folder = (path: string) => path.slice(0, -baseName(path).length - 1);
</script>

<main>
  <h1>Open a video, a recording, a picture or a text</h1>
  <p class="muted">Choose it, or drop it anywhere on this page. It is read where it is, and never changed.</p>
  <p class="muted">Next, you say what to do with it: change its audio, split it, take pictures, transcribe it, separate its voice from its music or archive it. A picture can lose its background, and a text can be read aloud.</p>
  <button type="button" class="primary" onclick={() => app.attempt(() => app.pickFile())} disabled={app.busy}>
    <Icon name="folder" /> Open… <kbd>Ctrl+O</kbd>
  </button>
  <div class="text">
    <button type="button" onclick={() => app.attempt(() => app.write())} disabled={app.busy}><Icon name="pencil" /> Write or paste a text</button>
    <span class="muted">To hear it read aloud, in Spanish.</span>
  </div>
  <PathBox label="Or paste its path" onPath={(path) => app.attempt(() => app.open(path))} />
  {#if app.recent.length}
    <section>
      <h2>Recent <button type="button" class="link" onclick={() => app.attempt(() => app.clearRecent())}>Forget them</button></h2>
      <ul>
        {#each app.recent as path (path)}
          <li><button type="button" class="quiet" onclick={() => app.attempt(() => app.open(path))} title={path}>
            <span>{baseName(path)}</span><span class="hint">{folder(path)}</span>
          </button></li>
        {/each}
      </ul>
    </section>
  {/if}
</main>

<style>
  main { display: grid; align-content: start; justify-items: start; gap: var(--space-4); width: min(40rem, 100% - 2rem); margin: 4rem auto; }
  main > :global(form), section { width: 100%; }
  .text { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2) var(--space-3); }
  h1 { font-size: var(--text-lg); }
  h2 { display: flex; justify-content: space-between; align-items: baseline; font-size: var(--text-md); margin-bottom: var(--space-2); }
  ul { margin: 0; padding: 0; list-style: none; }
  li button { display: grid; justify-content: start; justify-items: start; gap: 0; width: 100%; padding: var(--space-2); text-align: left; overflow-wrap: anywhere; }
</style>
