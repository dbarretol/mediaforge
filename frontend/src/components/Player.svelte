<script lang="ts">
/** The video, its timeline and, played apart, the sounds that the browser cannot mix by itself. */
import { onMount, type Snippet } from 'svelte';
import { api, fileUrl, type Media, previewUrl } from '../api';
import { app } from '../state/app.svelte';
import { OffsetSound, type Source } from '../state/sound';
import { clock, parseClock } from '../state/time';
import Icon from './Icon.svelte';

let {
  media,
  added = null,
  levels = [],
  own = true,
  marks = [],
  waves,
}: {
  media: Media;
  /** A sound heard over the video, with its offset. */
  added?: Source | null;
  /** How loud each of its tracks is, if it has several. */
  levels?: number[];
  /** Whether the video's own sound is heard. */
  own?: boolean;
  marks?: number[];
  /** Drawn over the position, and instead of an empty picture. It is told whether it plays. */
  waves?: Snippet<[boolean]>;
} = $props();

let video: HTMLVideoElement;
let playing = $state(false);
let volume = $state(1);
let source = $state<'file' | 'broken' | 'preview'>('file');
let previewJob = $state<number | null>(null);

const job = $derived(app.jobs.find((j) => j.id === previewJob));
const first = $derived(media.sounds[0]);
const native = $derived(source === 'file' && (!media.picture || !first || first.heard));
const length = $derived(media.duration);

let context: AudioContext | null = null;
let gain: GainNode | null = null;
let addedSound = $state.raw<OffsetSound | null>(null);
let ownSound = $state.raw<OffsetSound | null>(null);

const addedSource = $derived(added);
const ownSource = $derived<Source | null>(
  own && !native && first
    ? {
        tracks: [{ path: media.path, stream: first.index }],
        duration: first.duration,
        offset: 0,
      }
    : null,
);

$effect(() => {
  // Only who adjusts a sound needs it exact. In a song, each correction is heard as a small cut.
  const tolerance = !media.picture ? 0.05 : waves ? 0.03 : 0.008;
  for (const sound of [addedSound, ownSound]) if (sound) sound.tolerance = tolerance;
});
// Before the source, which takes them when it starts.
$effect(() => {
  if (addedSound) addedSound.levels = levels;
});
$effect(() => {
  if (addedSound) addedSound.source = addedSource;
});
$effect(() => {
  if (ownSound) ownSound.source = ownSource;
});
$effect(() => {
  video.muted = !own || !native;
  video.volume = volume;
  if (gain) gain.gain.value = volume;
});
$effect(() => {
  if (job?.state === 'done') source = 'preview';
});

onMount(() => {
  context = new AudioContext();
  gain = context.createGain();
  gain.connect(context.destination);
  addedSound = new OffsetSound(context, gain);
  ownSound = new OffsetSound(context, gain);
  for (const sound of [addedSound, ownSound]) {
    sound.onProblem = (text) => {
      app.notice = { tone: 'error', text };
    };
  }
  app.player = { seek, toggle, play, step, pause: () => video.pause() };
  if (app.moment) seek(app.moment); // back from choosing another tool
  let request = video.requestVideoFrameCallback(shown);

  function shown(_: number, frame: VideoFrameCallbackMetadata) {
    // First, so that no problem with the sound can leave the position still.
    request = video.requestVideoFrameCallback(shown);
    app.moment = frame.mediaTime;
    if (!video.paused && !video.seeking) {
      for (const sound of [addedSound, ownSound]) {
        sound?.follow({ moment: frame.mediaTime, at: frame.expectedDisplayTime });
      }
    }
  }

  return () => {
    video.cancelVideoFrameCallback(request);
    // Otherwise the browser keeps reading the file for a while, and it could not be deleted.
    video.removeAttribute('src');
    video.load();
    app.player = null;
    void context?.close();
  };
});

// Without picture there are no frames to follow, and `timeupdate` is too slow for the words.
$effect(() => {
  if (media.picture || !playing) return;
  let request = requestAnimationFrame(function follow() {
    app.moment = video.currentTime;
    if (!video.seeking) addedSound?.follow({ moment: app.moment, at: performance.now() });
    request = requestAnimationFrame(follow);
  });
  return () => cancelAnimationFrame(request);
});

function silence() {
  addedSound?.stop();
  ownSound?.stop();
}

function seek(moment: number) {
  silence();
  const to = Math.min(Math.max(0, moment), Math.max(0, length - 0.01));
  app.moment = to;
  video.currentTime = to;
  addedSound?.prepare(to);
  ownSound?.prepare(to);
}

function toggle() {
  if (source === 'broken') return;
  if (!video.paused) {
    video.pause();
    return;
  }
  play();
}

function play() {
  if (source === 'broken') return;
  void context?.resume();
  void app.attempt(() => video.play());
}

/** To the middle of the picture: at its edge, rounding could show the one before. */
function step(pictures: number) {
  video.pause();
  const rate = media.picture?.rate || 25;
  seek(app.moment + (pictures + 0.5) / rate);
}

async function makePreview() {
  await app.attempt(async () => {
    previewJob = (await api.preview(media.path)).id;
    await app.refresh();
  });
}

function goTo(e: Event & { currentTarget: HTMLInputElement }) {
  const moment = parseClock(e.currentTarget.value);
  if (moment === null) e.currentTarget.value = clock(app.moment);
  else seek(moment);
}
</script>

<section class={['player', { waves, sound: waves && !media.picture && source !== 'broken' }]} aria-label="Player">
  <div class="screen">
    <!-- svelte-ignore a11y_media_has_caption -->
    <!-- svelte-ignore a11y_click_events_have_key_events (the space bar does it) -->
    <!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
    <video
      bind:this={video}
      class={{ hidden: source === 'broken' }}
      src={source === 'preview' ? previewUrl(media.path) : fileUrl(media.path)}
      preload="auto"
      onclick={toggle}
      onplay={() => (playing = true)}
      onpause={() => { playing = false; silence(); }}
      onwaiting={silence}
      ontimeupdate={() => { if (!media.picture) app.moment = video.currentTime; }}
      onended={silence}
      onerror={() => { if (source === 'file') source = 'broken'; }}
    ></video>
    {#if source === 'broken' && !media.picture}
      <div class="broken"><p><strong>The browser cannot play this recording</strong> ({first?.codec}). It can still be transcribed or separated.</p></div>
    {:else if source === 'broken'}
      <div class="broken">
        <p><strong>The browser cannot show this video</strong> ({media.picture?.codec}).</p>
        <p>A small temporary copy can be made to watch it. The results still come from the original.</p>
        {#if job && (job.state === 'working' || job.state === 'waiting')}
          <progress value={job.progress} aria-label="Making the preview"></progress>
          <button type="button" onclick={() => api.cancel(job.id)}>Stop</button>
        {:else}
          {#if job?.state === 'failed'}<p class="callout error">{job.error}</p>{/if}
          <button type="button" class="primary" onclick={makePreview}>Make a preview</button>
        {/if}
      </div>
    {/if}
  </div>

  {@render waves?.(playing)}

  <div class="timeline">
    <input
      type="range"
      min="0"
      max={length}
      step="any"
      value={app.moment}
      oninput={(e) => seek(Number(e.currentTarget.value))}
      aria-label="Position in the video"
      aria-valuetext={clock(app.moment, 0)}
    />
    <div class="marks">
      {#each marks as mark, i (mark)}
        <button
          type="button"
          class={['mark', { here: Math.abs(mark - app.moment) < 0.003 }]}
          style:left="{(100 * mark) / length}%"
          onclick={() => seek(mark)}
          title={clock(mark)}
          aria-label="Go to mark {i + 1}, {clock(mark)}"
        ></button>
      {/each}
    </div>
  </div>

  <div class="controls">
    <button type="button" class="icon" onclick={() => step(-1)} aria-label="Previous picture" title="Previous picture ( , )"><Icon name="prev" /></button>
    <button type="button" class="icon" onclick={toggle} aria-label={playing ? 'Pause' : 'Play'} title="Play or pause (Space)">
      <Icon name={playing ? 'pause' : 'play'} />
    </button>
    <button type="button" class="icon" onclick={() => step(1)} aria-label="Next picture" title="Next picture ( . )"><Icon name="next" /></button>
    <input type="text" class="clock" value={clock(app.moment)} onchange={goTo} aria-label="Go to a time" spellcheck="false" />
    <span class="muted">of {clock(length, 0)}</span>
    <span class="space"></span>
    <label class="volume muted">Volume
      <input type="range" min="0" max="1" step="0.05" bind:value={volume} />
    </label>
  </div>
</section>

<style>
  .player { display: grid; grid-template-rows: minmax(0, 1fr) auto auto; gap: var(--space-2); min-height: 0; padding: var(--space-4); background: var(--canvas); }
  .player.waves { --names: 7.5rem; --wave: 4.5rem; --wave-many: 2.25rem; grid-template-rows: minmax(0, 1fr) auto auto auto; }
  .player.waves:has(:global(.mixer)) { --names: 20rem; }
  .player.waves .timeline { margin-left: var(--names); }
  .player.sound { --wave: 8rem; --wave-many: 5rem; grid-template-rows: minmax(0, 1fr) auto auto; }
  .sound .screen { display: none; }
  .screen { position: relative; min-height: 0; background: #000; border-radius: var(--radius); overflow: hidden; }
  video { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain; }
  .hidden { visibility: hidden; }
  .broken { position: absolute; inset: 0; display: grid; place-content: center; justify-items: center; gap: var(--space-3); padding: var(--space-4); text-align: center; color: #fff; }
  .timeline { position: relative; padding-bottom: 0.9rem; }
  .timeline input { display: block; width: 100%; }
  /* The thumb is 16 px wide, so its middle goes from 8 px to 8 px before the end. */
  .marks { position: absolute; inset: 1rem 8px 0; }
  .mark { position: absolute; width: 0.75rem; min-height: 0.9rem; padding: 0; translate: -50%; border: 0; border-radius: 0; background: var(--danger); clip-path: polygon(50% 0, 100% 45%, 100% 100%, 0 100%, 0 45%); }
  .mark:hover:not(:disabled) { background: var(--danger-strong); }
  .mark.here { background: var(--accent); }
  .controls { display: flex; align-items: center; gap: var(--space-2); }
  .clock { width: 7.5rem; }
  .space { flex: 1; }
  .volume { display: flex; align-items: center; gap: var(--space-2); }
  .volume input { width: 6rem; }
</style>
