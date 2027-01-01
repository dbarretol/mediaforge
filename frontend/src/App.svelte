<script lang="ts">
import { onMount, untrack } from 'svelte';
import { api, baseName, type Tool, type Waves } from './api';
import ArchivePanel from './components/ArchivePanel.svelte';
import CutoutPanel from './components/CutoutPanel.svelte';
import CutoutView from './components/CutoutView.svelte';
import Icon from './components/Icon.svelte';
import KeysDialog from './components/KeysDialog.svelte';
import MixerView from './components/MixerView.svelte';
import Modal from './components/Modal.svelte';
import MuxPanel from './components/MuxPanel.svelte';
import Notice from './components/Notice.svelte';
import PicturesPanel from './components/PicturesPanel.svelte';
import Player from './components/Player.svelte';
import Results from './components/Results.svelte';
import ReviewPanel from './components/ReviewPanel.svelte';
import SpeakPanel from './components/SpeakPanel.svelte';
import SpeakView from './components/SpeakView.svelte';
import SplitPanel from './components/SplitPanel.svelte';
import StartPage from './components/StartPage.svelte';
import StemsPanel from './components/StemsPanel.svelte';
import StemsView from './components/StemsView.svelte';
import ToolChooser from './components/ToolChooser.svelte';
import TranscribePanel from './components/TranscribePanel.svelte';
import { app, type Place } from './state/app.svelte';
import { neighbour } from './state/marks';
import { mixed, room, volumes } from './state/mixer';
import { clock, fileSize } from './state/time';
import { toolsFor } from './state/tools';

const tools = $derived(toolsFor(app.video));

const facts = $derived.by(() => {
  if (!app.video) return '';
  const { picture, still, duration, size } = app.video;
  const shape = picture && `${picture.width}×${picture.height}`;
  return [shape, !still && clock(duration, 0), fileSize(size)].filter(Boolean).join(' · ');
});

let hear = $state<'new' | 'own' | 'both'>('new');
let split = $state<ReturnType<typeof SplitPanel> | undefined>();
let over = $state(false);
/** While something of the page itself is dragged, such as a result: it is not a file to open. */
let inside = false;

const track = $derived(app.tool === 'mux' ? app.audio?.sounds[0] : undefined);
/** Of the separated song: the song itself is 0, and then come its parts. */
let part = $state(0);
let waves = $state.raw<Waves | null>(null);
/** Changes too if the same files are made again. */
const stemsKey = $derived(app.stems && `${app.stems.files[0]} ${app.stems.modified}`);
$effect(() => {
  const key = stemsKey;
  const song = app.video?.path;
  const track = app.options.stems.track;
  part = 0;
  waves = null;
  if (!key || !song) return;
  const files = untrack(() => app.stems?.files ?? []);
  void app.attempt(async () => {
    // So that they can be listened to in step with the song.
    for (const file of files) await api.open(file, true);
    const found = await api.waves(song, files, track);
    if (key === stemsKey) waves = found;
  });
});
const mixing = $derived(Boolean(app.stems && app.options.stems.mixing));
/** What the mix has, and how loud. Apart from the sound, which does not start again with them. */
const mix = $derived(mixed(app.stems?.names ?? []));
const levels = $derived(volumes(mix, app.options.stems.faders));
const lowered = $derived.by(() => {
  if (!mixing || !waves || !app.stems) return [];
  const { names } = app.stems;
  const drawn = waves.sounds;
  const less = room(
    mix.map((name) => drawn[names.indexOf(name) + 1] ?? []),
    levels,
  );
  return levels.map((level) => level * less);
});
/** Heard instead of the sound of the file, if it is not that one. */
const stem = $derived.by(() => {
  if (!app.video || !app.stems || !waves) return null;
  const { path, duration, sounds } = app.video;
  if (mixing) {
    const { names, files } = app.stems;
    const tracks = mix.map((name) => ({ path: files[names.indexOf(name)], stream: 0 }));
    return { tracks, duration, offset: 0 };
  }
  if (part) {
    // Another result can have fewer parts, for a moment before going back to the song.
    const file = app.stems.files[part - 1];
    return file ? { tracks: [{ path: file, stream: 0 }], duration, offset: 0 } : null;
  }
  return waves.stream === sounds[0]?.index
    ? null
    : { tracks: [{ path, stream: waves.stream }], duration, offset: 0 };
});

const added = $derived(
  stem
    ? stem
    : track && app.audio && hear !== 'own'
      ? {
          tracks: [{ path: app.audio.path, stream: track.index }],
          duration: track.duration,
          offset: app.draft.offset,
        }
      : null,
);

onMount(() => {
  void app.start();
});

$effect(() => {
  const name = app.video?.name ?? (app.script && (app.script.file?.name ?? 'Text'));
  document.title = name ? `${name} – mediaforge` : 'mediaforge';
});

// Each screen is a step for the Back button of the browser, and survives reloading.
$effect(() => {
  const place: Place | null = app.video
    ? { video: app.video.path, tool: app.tool }
    : app.script && { text: app.script.file?.path ?? null };
  if (!app.ready || JSON.stringify(history.state) === JSON.stringify(place)) return;
  history.pushState(place, '', location.pathname);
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
  if (!app.video || app.video.still || e.altKey) return; // a picture has no player
  // The controls keep the keys they already use.
  if (e.key === ' ' && at.matches('button, a, summary, input:not([type=range])')) return;
  // Those of the mixer move with the arrows, as the position has its own slider.
  if (at.closest('.mixer') && at.matches('input') && /^(Arrow|Home|End)/.test(e.key)) return;
  if (at.matches('input[type=radio]') && e.key.startsWith('Arrow')) return;
  const action = PLAIN[e.key.length === 1 ? e.key.toLowerCase() : e.key];
  if (action) {
    e.preventDefault();
    action(e.shiftKey);
  }
}

const CONTROL: Record<string, () => void> = {
  o: () => app.attempt(() => app.pickFile()),
  s: () => {
    if (app.review)
      void app.review.flush().then((saved) => saved && app.say('Everything is saved.'));
    else if (app.tool === 'split' && split) void split.save();
    else app.say('Everything is already saved.');
  },
  ' ': () => app.player?.toggle(),
  g: () => app.action?.run?.(),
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
  if (file && !inside) void app.attempt(() => app.drop(file));
}
</script>

{#snippet drawn(playing: boolean)}
  {#if mixing}<MixerView names={app.stems?.names ?? []} {mix} {levels} {waves} length={app.video?.duration ?? 1} />
  {:else}<StemsView names={app.stems?.names ?? []} {waves} {playing} length={app.video?.duration ?? 1} bind:heard={part} />{/if}
{/snippet}

<svelte:window
  {onkeydown}
  {onbeforeunload}
  onpopstate={(e) => app.attempt(() => app.visit(e.state))}
  ondragstart={() => (inside = true)}
  ondragend={() => (inside = false)}
  ondragover={(e) => { e.preventDefault(); over = !inside; }}
  ondragleave={(e) => { if (!e.relatedTarget) over = false; }}
  ondrop={drop}
/>

<div class={['app', { over }]}>
  <header>
    <strong class="brand">mediaforge</strong>
    {#if app.video}
      <span class="title" title={app.video.path}>{app.video.name}</span>
      <span class="muted facts">{facts}</span>
      <button type="button" class="quiet" onclick={() => app.close()}>Close</button>
    {/if}
    {#if app.script}
      <span class="title" title={app.script.file?.path}>{app.script.file?.name ?? 'Text'}</span>
      <button type="button" class="quiet" onclick={() => app.close()}>Close</button>
    {/if}
    <span class="space"></span>
    {#if app.busy}<span class="muted" role="status">Opening…</span>{/if}
    {#if app.action?.why && !app.review}<span class="muted why" title={app.action.why}>{app.action.why}</span>{/if}
    {#if app.video && app.tool && !app.video.still}
      <button type="button" class="icon quiet" onclick={() => app.undo()} disabled={!app.canUndo} aria-label="Undo" title="Undo (Ctrl+Z)"><Icon name="undo" /></button>
      <button type="button" class="icon quiet" onclick={() => app.redo()} disabled={!app.canRedo} aria-label="Redo" title="Redo (Ctrl+Y)"><Icon name="redo" /></button>
    {/if}
    <button type="button" class="icon quiet" onclick={() => (app.keysShown = true)} aria-label="Keys" title="Keys (?)"><Icon name="keyboard" /></button>
    <Results />
    {#if app.action}
      <button type="button" class="primary" onclick={() => app.action?.run?.()} disabled={!app.action.run} title="Ctrl+G">{app.action.label}</button>
    {/if}
  </header>

  {#if app.notice}
    <Notice tone={app.notice.tone} onDismiss={() => (app.notice = null)}>{app.notice.text}</Notice>
  {/if}

  {#if app.script}
    <div class="work">
      {#key app.script}
        <SpeakView script={app.script} />
        <aside>
          <nav aria-label="Tools"><h1>Speak</h1></nav>
          <div class="panel"><SpeakPanel script={app.script} /></div>
        </aside>
      {/key}
    </div>
  {:else if app.video && app.tool}
    <div class={['work', { review: app.review }]}>
      {#key app.video}
        {#if app.video.still}<CutoutView media={app.video} />{:else}
        <Player media={app.video} {added} levels={lowered} own={!stem && (!track || hear !== 'new')} marks={app.marks} waves={app.stems && drawn} />{/if}
        <aside>
          {#if app.review}{#key app.review}<ReviewPanel review={app.review} />{/key}{:else}
          <nav aria-label="Tools">
            {#if tools.length > 1}
              <select aria-label="Tool" value={app.tool} onchange={(e) => (app.tool = e.currentTarget.value as Tool)}>
                {#each tools as { id, name } (id)}<option value={id}>{name}</option>{/each}
              </select>
              <button type="button" class="link" onclick={() => (app.tool = null)}>All tools</button>
            {:else}<h1>{tools[0].name}</h1>{/if}
          </nav>
          <div class="panel">
            {#if app.tool === 'mux'}<MuxPanel bind:hear />
            {:else if app.tool === 'split'}<SplitPanel bind:this={split} />
            {:else if app.tool === 'transcribe'}<TranscribePanel />
            {:else if app.tool === 'stems'}<StemsPanel />
            {:else if app.tool === 'cutout'}<CutoutPanel />
            {:else if app.tool === 'archive'}<ArchivePanel />
            {:else}{#key app.tool}<PicturesPanel kind={app.tool} />{/key}{/if}
          </div>
          {/if}
        </aside>
      {/key}
    </div>
  {:else}
    <div class="start">{#if app.video}{#key app.video}<ToolChooser />{/key}{:else if app.ready}<StartPage />{/if}</div>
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
  .why { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  header button { flex: none; }
  .work { flex: 1; display: grid; grid-template-columns: minmax(0, 1fr) 24rem; min-height: 0; }
  .work.review { grid-template-columns: minmax(0, 1fr) minmax(22rem, 45%); }
  aside { display: flex; flex-direction: column; min-height: 0; border-left: 1px solid var(--line); background: var(--paper); }
  nav { display: flex; align-items: center; justify-content: space-between; gap: var(--space-3); padding: var(--space-2) var(--space-4); border-bottom: 1px solid var(--line); }
  nav select, nav h1 { font-size: var(--text-md); font-weight: 700; }
  nav select { flex: 1; max-width: 13rem; }
  .panel { flex: 1; overflow-y: auto; }
  .start { flex: 1; overflow-y: auto; }
  .choice { justify-content: start; height: auto; padding: var(--space-2); text-align: left; overflow-wrap: anywhere; font-weight: 400; }
  @media (max-width: 50rem) {
    .work, .work.review { grid-template-columns: 1fr; grid-template-rows: minmax(16rem, 1fr) minmax(0, 1fr); }
    .facts, .why { display: none; }
  }
</style>
