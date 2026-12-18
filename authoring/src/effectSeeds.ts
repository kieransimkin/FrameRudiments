import type {Document} from './model.ts';
import type {EffectNode} from './graphEditor.ts';

type SeedMode = 'inherit' | 'fixed' | 'frames' | 'beats' | 'keys';
export type Stage = 'structure' | 'detail';
export type SeedEdit = {mode: SeedMode; start: number; interval: number; step: number; keys: string;
  interpolation: 'linear' | 'smoothstep' | 'hold'};

export function seedEdit(node: EffectNode, stage: Stage): SeedEdit {
  const name = 'ai_' + stage + '_seed';
  const sequence = node[name + '_sequence'] as Document | undefined;
  const model = node.rastermoves as Document;
  const depth = Number(node.ai_passes ?? 2);
  const inherited = node.ai_seed_target && node.ai_seed_target !== 'both' && node.ai_seed_target !== stage
    ? undefined : node.ai_seed;
  const start = node[name] ?? inherited ?? model.lod_depth_settings?.[depth]?.seed ??
    model.refinement.options?.seed ?? 2028 + depth - 1;
  return {
    mode: sequence?.keys ? 'keys' : sequence?.every_frames ? 'frames' : sequence?.every_beats ? 'beats' :
      node[name] === undefined ? 'inherit' : 'fixed',
    start: Number(start),
    interval: sequence?.every_frames ?? sequence?.every_beats ?? 1,
    step: sequence?.step ?? 1,
    interpolation: sequence?.interpolation ?? 'linear',
    keys: sequence?.keys?.map((k: Document) => k.frame + ' ' + k.seed).join('\n') ?? '0 ' + start,
  };
}

function sequenceFor(edit: SeedEdit) {
  if (!Number.isFinite(edit.start) || edit.start > Number.MAX_SAFE_INTEGER || edit.start < 0)
    throw Error('Choose a non-negative seed within the editor’s precision.');
  if (edit.mode === 'fixed') return;
  if (!['linear','smoothstep','hold'].includes(edit.interpolation)) throw Error('Choose a seed interpolation.');
  const timing = edit.interpolation === 'linear' ? {} : {interpolation: edit.interpolation};
  if (edit.mode === 'keys') {
    let previous = -1;
    const keys = edit.keys.trim().split(/\r?\n/).map(line => {
      if (!/^\d+\s+(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?$/i.test(line.trim())) throw Error('Enter a frame and seed on each line.');
      const [frame, seed] = line.trim().split(/\s+/).map(Number);
      if (!Number.isSafeInteger(frame) || frame <= previous || !Number.isFinite(seed) || seed > Number.MAX_SAFE_INTEGER)
        throw Error('Choose increasing frames and seeds within the editor’s precision.');
      previous = frame;
      return {frame, seed};
    });
    if (keys.length > 1024) throw Error('Use at most 1024 seed changes.');
    return {keys, ...timing};
  }
  if (!Number.isFinite(edit.step) || Math.abs(edit.step)>Number.MAX_SAFE_INTEGER) throw Error('Use a finite seed step.');
  if (edit.mode === 'frames' && Number.isSafeInteger(edit.interval) && edit.interval >= 1)
    return {every_frames: edit.interval, step: edit.step, ...timing};
  if (edit.mode === 'beats' && edit.interval >= 1/64 && edit.interval <= 4096)
    return {every_beats: edit.interval, step: edit.step, ...timing};
  throw Error('Use whole frames or a beat interval between 1/64 and 4096.');
}

export function withSeeds(project: Document, id: string, changes: Partial<Record<Stage, SeedEdit>>, fade: number) {
  const copy = structuredClone(project);
  const node = copy.effect_graph?.nodes.find((n: EffectNode) => n.id === id);
  if (node?.type !== 'ai_redetail' || !node.rastermoves?.refinement)
    throw Error('Choose an AI detail node with a diffusion model.');
  if (!Number.isSafeInteger(fade) || fade < 0 || fade > 4096 || (fade && node.ai_reference !== 'plate'))
    throw Error('Use a fixed background for a seed fade of up to 4096 frames.');
  if (fade) node.ai_seed_fade_frames = fade;
  else delete node.ai_seed_fade_frames;
  for (const stage of ['structure', 'detail'] as const) {
    const edit = changes[stage];
    if (!edit) continue;
    const name = 'ai_' + stage + '_seed';
    delete node[name + '_sequence'];
    if (edit.mode === 'inherit') delete node[name];
    else {
      const sequence = sequenceFor(edit);
      node[name] = edit.start;
      if (sequence) node[name + '_sequence'] = sequence;
    }
  }
  return copy;
}
