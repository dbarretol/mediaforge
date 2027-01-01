<script lang="ts">
import { api, baseName, type CutoutModel, type Defaults, type Job } from '../api';
import { app } from '../state/app.svelte';
import { fileSize } from '../state/time';
import { several } from '../state/tools';
import FileList from './FileList.svelte';
import Icon from './Icon.svelte';
import Modal from './Modal.svelte';
import ModelStatus from './ModelStatus.svelte';
import Tip from './Tip.svelte';

const NAMES: Record<CutoutModel, string> = { birefnet: 'BiRefNet lite', rmbg: 'RMBG 1.4' };

let files = $state.raw<string[]>([]);
const options = app.options.cutout;
let found = $state.raw<Defaults['cutout_models'] | null>(null);
let removing = $state<CutoutModel | null>(null);

// Again when a job ends: by then the model may be here.
const ended = $derived(
  app.jobs.filter(
    (j) => ['cutout', 'models'].includes(j.tool) && !['waiting', 'working'].includes(j.state),
  ).length,
);
$effect(() => {
  void ended;
  void app.attempt(look);
});
async function look() {
  found = (await api.defaults()).cutout_models;
}

const active = $derived(app.jobs.filter((j) => ['waiting', 'working'].includes(j.state)));
const busy = $derived(active.some((j) => ['models', 'cutout'].includes(j.tool)));
const download = $derived(found?.[options.model].to_download);

async function getModel(which: CutoutModel) {
  await app.attempt(async () => {
    await api.downloadModels(which);
    await app.refresh();
  });
}

async function removeModel() {
  const which = removing;
  removing = null;
  if (!which) return;
  await app.attempt(async () => {
    const { size, freed } = await api.removeModels(which);
    const rest = freed < size ? ` Another copy still uses ${fileSize(size - freed)}.` : '';
    app.say(`${NAMES[which]} deleted. Space freed: ${fileSize(freed)}.${rest}`);
  });
  await app.attempt(look);
}

async function pickFolder() {
  await app.attempt(async () => {
    const [folder] = await api.pick('folder');
    if (folder) options.outputDir = folder;
  });
}

/** The last cutout of this picture, which may not be good enough. */
const made = $derived(
  app.jobs.findLast(
    (j) => j.tool === 'cutout' && j.source === app.video?.path && j.state === 'done',
  ),
);

/** Do only that one again, in the same place and in another file. */
const again = ({ source, outputs: [result] }: Job) =>
  app.run('cutout', {
    pictures: [source],
    model: 'birefnet',
    processor: options.processor,
    format: result.endsWith('.webp') ? 'webp' : 'png',
    outlines: made?.cutout?.drawn ? options.outlines : [],
    output_dir: result.slice(0, -baseName(result).length - 1),
    overwrite: false,
  });

async function cutDrawn(body: object) {
  options.drawing = false;
  await app.run('cutout', body);
}

$effect(() => {
  const body = {
    pictures: files,
    model: options.model,
    processor: options.model === 'birefnet' && options.processor,
    format: options.format,
    output_dir: options.outputDir,
    overwrite: options.overwrite,
  };
  if (options.drawing) {
    const { outlines } = options;
    const drawn = { ...body, pictures: [app.video?.path], outlines, overwrite: false };
    return app.offer({
      label: download ? 'Download and keep only this' : 'Keep only this',
      run: outlines.length ? () => void cutDrawn(drawn) : null,
      why: outlines.length ? undefined : 'Draw around what you want to keep.',
    });
  }
  return app.offer({
    label: several(
      download ? 'Download and cut out' : files.length > 1 ? 'Cut out' : 'Remove the background',
      files.length,
      'pictures',
    ),
    run: files.length ? () => app.run('cutout', body) : null,
  });
});
</script>

{#if made && !options.drawing}
  <section>
    <h2>Not good enough?</h2>
    <p class="hint">Draw around what you want to keep. The model looks at the original again, but only there, and
      the rest goes. It helps most when the background is full of things. This cutout stays, and you can compare them.</p>
    <button type="button" onclick={() => (options.drawing = true)}><Icon name="pencil" /> {made.cutout?.drawn ? 'Change what you drew' : 'Draw around it'}</button>
    {#if made.cutout?.model === 'rmbg'}
    <p class="hint">Or try the other model. BiRefNet lite is a little more precise, above all with hair.
      {#if found?.birefnet.to_download}It is downloaded first ({fileSize(found.birefnet.to_download)}).{/if}
      The first time takes about a minute, and up to 7 GB of memory.</p>
    <button type="button" onclick={() => again(made)} disabled={busy}>Try with BiRefNet lite</button>
    {/if}
  </section>
{/if}

<section>
  <h2>Remove the background</h2>
  <fieldset>
    <legend>Model</legend>
    <div class="choice"><label class="check"><input type="radio" value="rmbg" bind:group={options.model} />
      <span>RMBG 1.4<span class="hint">The usual one: light and quick. <strong>For non-commercial use only.</strong></span></span></label>
      <Tip about="RMBG 1.4"><strong>RMBG 1.4</strong>
        <ul>
          <li>By BRIA AI. Its license does not allow commercial use.</li>
          <li>Takes about 2 seconds for each picture, on the processor.</li>
          <li>Needs up to 2 GB of memory, and 176 MB of disk.</li>
          <li>Now and then it loses thin things, such as whiskers.</li>
        </ul></Tip></div>
    {@render status('rmbg')}
    <div class="choice"><label class="check"><input type="radio" value="birefnet" bind:group={options.model} />
      <span>BiRefNet lite<span class="hint">A little better at hair and fine edges. Try it when the other is not enough.</span></span></label>
      <Tip about="BiRefNet lite"><strong>BiRefNet lite</strong>
        <ul>
          <li>Uses an Intel graphics card if there is one: about 3 seconds for each picture, and 9 without it.</li>
          <li>The first picture takes about a minute, as the card is compared with the processor.</li>
          <li>Needs up to 7 GB of memory: close what you do not need.</li>
          <li>Takes 224 MB, and 290 MB more once it is prepared for the card.</li>
        </ul></Tip></div>
    {@render status('birefnet')}
  </fieldset>
  {#if options.model === 'birefnet'}
    <label class="check"><input type="checkbox" bind:checked={options.processor} />
      <span>Do not use the graphics card<span class="hint">Slower. For when the card gives problems.</span></span></label>
  {/if}
  <fieldset>
    <legend>Save as</legend>
    <label class="check"><input type="radio" value="png" bind:group={options.format} />
      <span>PNG<span class="hint">Loses nothing, and opens everywhere. It takes more than a JPEG.</span></span></label>
    <label class="check"><input type="radio" value="webp" bind:group={options.format} />
      <span>WebP<span class="hint">Several times smaller, for a little loss of colour. Some older programs do not open it.</span></span></label>
  </fieldset>
  <p class="callout warn">Glass, smoke and other transparent things often come out wrong: look at the result.</p>
  {#if download}
    <p class="callout warn">{NAMES[options.model]} is downloaded first ({fileSize(download)}), from Hugging Face.
      {found?.[options.model].licence}</p>
  {/if}
  <p class="hint">All the work is done on this computer. The result is transparent and of the same size, <em>name</em>_cutout_{options.model}.{options.format}.</p>
</section>

<section>
  <h2>Pictures</h2>
  <FileList bind:files bind:more={options.more} kind="pictures" />
  <label class="check"><input type="checkbox" bind:checked={options.overwrite} />
    <span>Replace existing results<span class="hint">Otherwise, a new cutout gets a number: _2, _3…</span></span></label>
  <details open={Boolean(options.outputDir)}>
    <summary>Where the results go</summary>
    <div class="row">
      <button type="button" onclick={pickFolder}><Icon name="folder" /> Another folder…</button>
      {#if options.outputDir}<button type="button" class="quiet" onclick={() => (options.outputDir = null)}>Beside each picture</button>{/if}
    </div>
    <p class="path">{options.outputDir ?? 'Beside each picture.'}</p>
  </details>
</section>

{#snippet status(which: CutoutModel)}
  {#if found}
    <ModelStatus name={NAMES[which]} state={found[which]} {busy}
      job={active.find((j) => j.tool === 'models' && j.title === NAMES[which])}
      onDownload={() => getModel(which)} onRemove={() => (removing = which)} />
  {/if}
{/snippet}

{#if removing && found}
  <Modal title="Delete {NAMES[removing]}?" onClose={() => (removing = null)} onSubmit={removeModel}>
    <p>This frees {fileSize(found[removing].size)}. Your cutouts stay.</p>
    <p class="hint">It is downloaded again when you need it.</p>
    {#snippet buttons()}<button type="submit" class="danger solid">Delete</button>{/snippet}
  </Modal>
{/if}

<style>
  .choice { display: flex; align-items: start; justify-content: space-between; gap: var(--space-2); }
  .callout { overflow-wrap: anywhere; }
</style>
