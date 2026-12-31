<script lang="ts">
import { onMount } from 'svelte';
import { baseName, type Tool } from './api';
import ArchivePanel from './components/ArchivePanel.svelte';
import Icon from './components/Icon.svelte';
import JobsPanel from './components/JobsPanel.svelte';
import KeysDialog from './components/KeysDialog.svelte';
import Modal from './components/Modal.svelte';
import MuxPanel from './components/MuxPanel.svelte';
import Notice from './components/Notice.svelte';
import PicturesPanel from './components/PicturesPanel.svelte';
import Player from './components/Player.svelte';
import ReviewPanel from './components/ReviewPanel.svelte';
import SplitPanel from './components/SplitPanel.svelte';
import StartPage from './components/StartPage.svelte';
import TranscribePanel from './components/TranscribePanel.svelte';
import { app } from './state/app.svelte';
import { neighbour } from './state/marks';
import { clock, fileSize } from './state/time';

const TOOLS: [Tool, string][] = [
  ['mux', 'Mux'],
  ['split', 'Split'],
  ['sheet', 'Sheet'],
  ['snapshots', 'Snapshots'],
  ['transcribe', 'Transcribe'],
  ['archive', 'Archive'],
];
/** A recording without picture can only be transcribed. */
const tools = $derived(TOOLS.filter(([tool]) => app.video?.picture || tool === 'transcribe'));

let hear = $state<'new' | 'own' | 'both'>('new');
let split = $state<ReturnType<typeof SplitPanel> | undefined>();
let over = $state(false);

const track = $derived(app.tool === 'mux' ? app.audio?.sounds[0] : undefined);
const added = $derived(
  track && app.audio && hear !== 'own'
    ? {
        path: app.audio.path,
        stream: track.index,
        duration: track.duration,
        offset: app.draft.offset,
      }
    : null,
);

onMount(() => {
  void app.start();
});

$effect(() => {
  document.title = app.video ? `${app.video.name} – mediaforge` : 'mediaforge';
});

function onbeforeunload(e: BeforeUnloadEvent) {
  if (!app.review?.pending) return;
  e.preventDefault();
  void app.review.flush();
}

function onkeydown(e: KeyboardEvent) {
  if (document.querySelector('dialog[open]')) return;
  const at = e.target as HTMLElement;
  if (e.ctrlKey || e.metaKey) {
    // What is being typed has its own undo.
    if (at.matches('textarea') && /^[zy]$/i.test(e.key)) return;
    const action = CONTROL[e.shiftKey ? `shift+${e.key.toLowerCase()}` : e.key.toLowerCase()];
    if (action) {
      e.preventDefault();
      action();
    }
    return;
  }
  if (at.matches('input:not([type=checkbox], [type=radio], [type=range]), select, textarea'))
    return;
  if (e.key === '?') app.keysShown = true;
  if (!app.video || e.altKey) return;
  // The controls keep the keys they already use.
  if (e.key === ' ' && at.matches('button, a, summary, input:not([type=range])')) return;
  if (at.matches('input[type=radio]') && e.key.startsWith('Arrow')) return;
  const action = PLAIN[e.key.length === 1 ? e.key.toLowerCase() : e.key];
  if (action) {
    e.preventDefault();
    action(e.shiftKey);
  }
}

const CONTROL: Record<string, () => void> = {
  o: () => app.attempt(() => app.pickVideo()),
  s: () => {
    if (app.review)
      void app.review.flush().then((saved) => saved && app.say('Everything is saved.'));
    else if (app.tool === 'split' && split) void split.save();
    else app.say('Everything is already saved.');
  },
  ' ': () => app.player?.toggle(),
  g: () => app.generate?.(),
  z: () => app.undo(),
  y: () => app.redo(),
  'shift+z': () => app.redo(),
};

const PLAIN: Record<string, (shift: boolean) => void> = {
  ' ': () => app.player?.toggle(),
  ArrowLeft: (shift) => app.player?.seek(app.moment - (shift ? 1 : 5)),
  ArrowRight: (shift) => app.player?.seek(app.moment + (shift ? 1 : 5)),
  ',': () => app.player?.step(-1),
  '.': () => app.player?.step(1),
  Home: () => app.player?.seek(0),
  End: () => app.player?.seek(Number.MAX_VALUE),
  e: () => app.review?.edit(app.moment),
  m: () => app.mark(),
  n: (shift) => {
    const mark = neighbour(app.marks, app.moment, !shift);
    if (mark !== null) app.player?.seek(mark);
  },
  Delete: () => {
    const left = app.marks.filter((m) => Math.abs(m - app.moment) >= 0.003);
    if (left.length < app.marks.length) app.setMarks(left);
  },
  '[': () => nudge(-10),
  ']': () => nudge(10),
  '{': () => nudge(-100),
  '}': () => nudge(100),
};

function nudge(ms: number) {
  if (app.tool !== 'mux' || !app.audio) return;
  app.change({ offset: Math.round(app.draft.offset * 1000 + ms) / 1000 });
}

function choose(path: string) {
  const use = app.choices?.use;
  app.choices = null;
  use?.(path);
}

function drop(e: DragEvent) {
  e.preventDefault();
  over = false;
  const file = e.dataTransfer?.files[0];
  if (file) void app.attempt(() => app.drop(file));
}
</script>

<svelte:window
  {onkeydown}
  {onbeforeunload}
  ondragover={(e) => { e.preventDefault(); over = true; }}
  ondragleave={(e) => { if (!e.relatedTarget) over = false; }}
  ondrop={drop}
/>

<div class={['app', { over }]}>
  <header>
    <strong class="brand">mediaforge</strong>
    {#if app.video}
      <span class="title" title={app.video.path}>{app.video.name}</span>
      <span class="muted facts">{#if app.video.picture}{app.video.picture.width}×{app.video.picture.height} · {/if}{clock(app.video.duration, 0)} · {fileSize(app.video.size)}</span>
      <button type="button" class="quiet" onclick={() => app.close()}>Close</button>
    {/if}
    <span class="space"></span>
    {#if app.busy}<span class="muted" role="status">Opening…</span>{/if}
    {#if app.video}
      <button type="button" class="icon quiet" onclick={() => app.undo()} disabled={!app.canUndo} aria-label="Undo" title="Undo (Ctrl+Z)"><Icon name="undo" /></button>
      <button type="button" class="icon quiet" onclick={() => app.redo()} disabled={!app.canRedo} aria-label="Redo" title="Redo (Ctrl+Y)"><Icon name="redo" /></button>
    {/if}
    <button type="button" class="icon quiet" onclick={() => (app.keysShown = true)} aria-label="Keys" title="Keys (?)"><Icon name="keyboard" /></button>
    {#if app.video}
      <button type="button" class="primary" onclick={() => app.generate?.()} disabled={!app.generate} title="Ctrl+G">Generate</button>
    {/if}
  </header>

  {#if app.notice}
    <Notice tone={app.notice.tone} onDismiss={() => (app.notice = null)}>{app.notice.text}</Notice>
  {/if}

  {#if app.video}
    <div class={['work', { review: app.review }]}>
      {#key app.video}
        <Player media={app.video} {added} own={!track || hear !== 'new'} marks={app.marks} />
        <aside>
          {#if app.review}{#key app.review}<ReviewPanel review={app.review} />{/key}{:else}
          <nav aria-label="Tools">
            {#each tools as [tool, name] (tool)}
              <button type="button" class="tab" aria-current={app.tool === tool ? 'page' : undefined} onclick={() => (app.tool = tool)}>{name}</button>
            {/each}
          </nav>
          <div class="panel">
            {#if app.tool === 'mux'}<MuxPanel bind:hear />
            {:else if app.tool === 'split'}<SplitPanel bind:this={split} />
            {:else if app.tool === 'transcribe'}<TranscribePanel />
            {:else if app.tool === 'archive'}<ArchivePanel />
            {:else}{#key app.tool}<PicturesPanel kind={app.tool} />{/key}{/if}
            <JobsPanel />
          </div>
          {/if}
        </aside>
      {/key}
    </div>
  {:else}
    <div class="start"><StartPage /><div class="results"><JobsPanel /></div></div>
  {/if}
</div>

{#if app.keysShown}<KeysDialog />{/if}
{#if app.choices}
  <Modal title="Which one?" onClose={() => (app.choices = null)}>
    <p class="muted">There are {app.choices.paths.length} copies of {baseName(app.choices.paths[0])}. The result is written beside the one you choose.</p>
    {#each app.choices.paths as path (path)}
      <button type="button" class="choice" onclick={() => choose(path)}>{path}</button>
    {/each}
  </Modal>
{/if}

<style>
  .app { display: flex; flex-direction: column; height: 100dvh; }
  .app.over { outline: 3px dashed var(--accent); outline-offset: -6px; }
  header { display: flex; align-items: center; gap: var(--space-2); padding: var(--space-2) var(--space-3); border-bottom: 1px solid var(--line); background: var(--paper); }
  .brand { margin-right: var(--space-2); }
  .title { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-weight: 600; }
  .facts { white-space: nowrap; }
  .space { flex: 1; }
  .work { flex: 1; display: grid; grid-template-columns: minmax(0, 1fr) 22rem; min-height: 0; }
  .work.review { grid-template-columns: minmax(0, 1fr) minmax(22rem, 45%); }
  aside { display: flex; flex-direction: column; min-height: 0; border-left: 1px solid var(--line); background: var(--paper); }
  nav { display: flex; border-bottom: 1px solid var(--line); }
  .tab { flex: auto; padding: 0 0.3rem; min-height: 2.5rem; border: 0; border-bottom: 3px solid transparent; border-radius: 0; background: none; }
  .tab[aria-current] { border-bottom-color: var(--accent); color: var(--accent-strong); }
  .panel { flex: 1; overflow-y: auto; }
  .start { flex: 1; overflow-y: auto; }
  .results { width: min(40rem, 100% - 2rem); margin: 0 auto 2rem; }
  .choice { justify-content: start; height: auto; padding: var(--space-2); text-align: left; overflow-wrap: anywhere; font-weight: 400; }
  @media (max-width: 50rem) {
    .work, .work.review { grid-template-columns: 1fr; grid-template-rows: minmax(16rem, 1fr) minmax(0, 1fr); }
    .facts { display: none; }
  }
</style>
