<script lang="ts">
/** A conversation, turn by turn: who says each one, in which order, and how it sounds. */
import { tick } from 'svelte';
import { api } from '../api';
import { app } from '../state/app.svelte';
import type { Script } from '../state/script.svelte';
import { addAfter, isBlank, move, other, swap, type Turn, turnOf } from '../state/turns';
import Icon from './Icon.svelte';
import Modal from './Modal.svelte';

let { script }: { script: Script } = $props();

const NAMES = { man: 'Man', woman: 'Woman' };
const turns = $derived(script.turns);
let list = $state<HTMLElement>();
let pasted = $state<string | null>(null);
/** The last one deleted, to bring it back. */
let gone = $state.raw<{ turn: Turn; at: number } | null>(null);

async function focus(at: number) {
  await tick();
  list?.querySelectorAll('textarea')[at]?.focus();
}

function add(at: number) {
  script.turns = addAfter(turns, at);
  void focus(at + 1);
}

function change(at: number, part: Partial<Turn>) {
  script.turns = turns.with(at, { ...turns[at], ...part });
}

function remove(at: number) {
  gone = turns[at].text.trim() ? { turn: turns[at], at } : null;
  const left = turns.toSpliced(at, 1);
  script.turns = left.length ? left : [turnOf('man')];
  void focus(Math.min(at, script.turns.length - 1));
}

function bringBack() {
  if (!gone) return;
  const { turn, at } = gone;
  script.turns = turns.toSpliced(at, 0, turn);
  gone = null;
  void focus(at);
}

function onkeydown(e: KeyboardEvent, at: number) {
  if (e.key !== 'Enter' || e.shiftKey || e.ctrlKey || e.isComposing) return;
  e.preventDefault();
  add(at);
}

async function usePasted() {
  const text = pasted ?? '';
  await app.attempt(async () => {
    const who = await script.readTurns(text);
    gone = null;
    if (who) app.say(who);
  });
  pasted = null;
}

// --- Listening to one ---

let heard = $state.raw<{ id: number; ready: boolean } | null>(null);
let player: HTMLAudioElement | null = null;
let url = '';

function quiet() {
  player?.pause();
  player = null;
  if (url) URL.revokeObjectURL(url);
  url = '';
  heard = null;
}
$effect(() => quiet);

async function listen(turn: Turn) {
  const again = heard?.id === turn.id;
  quiet();
  if (again) return;
  const mine = { id: turn.id, ready: false };
  heard = mine;
  await app.attempt(async () => {
    try {
      const sound = await api.sayTurn(app.options.speak.model, turn.voice, turn.text);
      if (heard !== mine) return; // another one was asked for meanwhile
      for (const one of document.querySelectorAll('audio')) one.pause();
      url = URL.createObjectURL(sound);
      player = new Audio(url);
      player.onended = quiet;
      heard = { id: turn.id, ready: true };
      await player.play();
    } catch (error) {
      if (heard === mine) quiet();
      throw error;
    }
  });
}
</script>

<div class="row tools">
  <button type="button" onclick={() => (pasted = '')}>Paste a script…</button>
  <button type="button" onclick={() => (script.turns = swap(turns))} disabled={isBlank(turns)}>Swap the voices</button>
  {#if gone}<button type="button" class="link" onclick={bringBack}>Bring back the deleted turn</button>{/if}
</div>

<ol bind:this={list} aria-label="Turns">
  {#each turns as turn, at (turn.id)}
    <li class={turn.voice}>
      <button type="button" class="voice" onclick={() => change(at, { voice: other(turn.voice) })}
        aria-label="Voice of turn {at + 1}: {NAMES[turn.voice]}" title="Change the voice">{NAMES[turn.voice]}</button>
      <textarea lang="es" rows="1" value={turn.text} oninput={(e) => change(at, { text: e.currentTarget.value })}
        onkeydown={(e) => onkeydown(e, at)} placeholder={at ? '' : 'Escribe lo que dice…'} aria-label="Text of turn {at + 1}"></textarea>
      <span class="actions">
        <button type="button" class="icon quiet" onclick={() => listen(turn)} disabled={!turn.text.trim()}
          aria-label={heard?.id === turn.id ? `Stop turn ${at + 1}` : `Listen to turn ${at + 1}`} title={heard?.id === turn.id ? 'Stop' : 'Listen'}>
          {#if heard?.id === turn.id && !heard.ready}<span class="wait" role="status" aria-label="Making it">…</span>
          {:else}<Icon name={heard?.id === turn.id ? 'pause' : 'play'} size={16} />{/if}</button>
        <button type="button" class="icon quiet" onclick={() => (script.turns = move(turns, at, -1))} disabled={at === 0} aria-label="Move turn {at + 1} up" title="Move up"><Icon name="up" size={16} /></button>
        <button type="button" class="icon quiet" onclick={() => (script.turns = move(turns, at, 1))} disabled={at === turns.length - 1} aria-label="Move turn {at + 1} down" title="Move down"><Icon name="down" size={16} /></button>
        <button type="button" class="icon quiet" onclick={() => remove(at)} disabled={turns.length === 1 && !turn.text} aria-label="Delete turn {at + 1}" title="Delete"><Icon name="trash" size={16} /></button>
      </span>
    </li>
  {/each}
</ol>
<div class="row">
  <button type="button" onclick={() => add(turns.length - 1)}>Add a turn</button>
  <span class="hint"><kbd>Enter</kbd> adds the next one, with the other voice. <kbd>Shift+Enter</kbd> starts a new line.</span>
</div>

{#if pasted !== null}
  <Modal title="Paste a script" onClose={() => (pasted = null)} onSubmit={usePasted}>
    <label class="field"><span>Who speaks goes above each turn</span>
      <textarea class="script" lang="es" rows="12" bind:value={pasted} placeholder={'=== Luis ===\nHola. ¿Cómo va el viaje?\n\n=== Ana ===\n¡Muy bien! Ya tengo los boletos.'}></textarea></label>
    <p class="hint">Two names, or <code>=== 1 ===</code> for the man and <code>=== 2 ===</code> for the woman. With names, the second one to speak is the woman: you can swap them later. <code>Ana: Hola.</code> also works.</p>
    {#if !isBlank(turns)}<p class="callout warn">It takes the place of the turns that are here now.</p>{/if}
    {#snippet buttons()}<button type="submit" class="primary" disabled={!pasted?.trim()}>Use it</button>{/snippet}
  </Modal>
{/if}

<style>
  ol { display: grid; align-content: start; gap: var(--space-2); margin: 0; padding: 0; list-style: none; }
  li { display: grid; grid-template-columns: 5rem minmax(0, 1fr) auto; align-items: start; gap: var(--space-2); padding: var(--space-2); border-radius: var(--radius-lg); background: var(--paper); }
  .voice { width: 100%; min-height: 2.25rem; }
  .man .voice, .man .voice:hover { background: var(--accent-bg); border-color: var(--accent-soft); }
  .woman .voice, .woman .voice:hover { background: var(--warn-bg); border-color: var(--warn-line); }
  textarea { width: 100%; padding: 0.35rem var(--space-2); resize: none; font: inherit; font-size: var(--text-md); line-height: 1.5; color: var(--ink); border: 1px solid var(--line); border-radius: var(--radius); background: var(--surface); field-sizing: content; }
  .script { resize: vertical; font-size: var(--text-sm); field-sizing: fixed; }
  .actions { display: flex; padding-top: 0.125rem; }
  .wait { font-weight: 700; }
  code { overflow-wrap: anywhere; }
  @media (max-width: 50rem) { li { grid-template-columns: 5rem 1fr; } textarea { grid-column: 1 / -1; grid-row: 2; } .actions { justify-self: end; } }
</style>
