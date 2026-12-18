import {useState} from 'react';
import type {Document} from './model.ts';
import type {EffectNode} from './graphEditor.ts';
import {seedEdit, withSeeds, type SeedEdit, type Stage} from './effectSeeds.ts';

type Props = {project: Document; node: EffectNode; save: (edit: () => Document) => void};

function SeedControls({label, value, change}: {
  label: string; value: SeedEdit; change: (next: SeedEdit) => void;
}) {
  const {mode, start, interval, step, keys} = value;
  const update = (fields: Partial<SeedEdit>) => change({...value, ...fields});
  return <fieldset>
    <legend>{label} seed</legend>
    <div className="fr-ramp-row">
      <label>Change<select aria-label={label + ' change'} value={mode}
        onChange={e => update({mode: e.target.value as SeedEdit['mode']})}>
        <option value="inherit">Use model or shared seed</option>
        <option value="fixed">Fixed</option>
        <option value="frames">Every N frames</option>
        <option value="beats">Every N beats</option>
        <option value="keys">Frame keys</option>
      </select></label>
      {mode !== 'inherit' && <label>Start<input aria-label={label + ' start'} type="number" step="any" required
        min={0} max={Number.MAX_SAFE_INTEGER} value={Number.isFinite(start) ? start : ''}
        onChange={e => update({start: e.target.valueAsNumber})}/></label>}
    </div>
    {(mode === 'frames' || mode === 'beats') && <div className="fr-ramp-row">
      <label>{mode === 'frames' ? 'Frames' : 'Beats'}<input aria-label={label + ' interval'} type="number" required
        step={mode === 'frames' ? 1 : 'any'} min={mode === 'frames' ? 1 : 1/64}
        max={mode === 'beats' ? 4096 : Number.MAX_SAFE_INTEGER} value={Number.isFinite(interval) ? interval : ''}
        onChange={e => update({interval: e.target.valueAsNumber})}/></label>
      <label>Step<input aria-label={label + ' step'} type="number" step="any" required value={Number.isFinite(step) ? step : ''}
        onChange={e => update({step: e.target.valueAsNumber})}/></label>
    </div>}
    {mode === 'keys' && <label>Frame and seed per line<textarea aria-label={label + ' keys'} required
      rows={3} value={keys} onChange={e => update({keys: e.target.value})}/></label>}
    {mode !== 'fixed' && mode !== 'inherit' && <label>Between seeds
      <select aria-label={label + ' interpolation'} value={value.interpolation}
        onChange={e => update({interpolation:e.target.value as SeedEdit['interpolation']})}>
        <option value="linear">Blend noise</option><option value="smoothstep">Ease noise in and out</option>
        <option value="hold">Hold then jump</option>
      </select></label>}
  </fieldset>;
}

export function SeedEditor({project, node, save}: Props) {
  const [changes, setChanges] = useState<Partial<Record<Stage, SeedEdit>>>({});
  const fixed = node.ai_reference === 'plate';
  return <details className="fr-ramp"><summary>Structure and detail seeds</summary>
    <p>{fixed ? 'Keep the structure fixed to change texture without redrawing the scene.' :
      'A fixed seed repeats the noise. Choose Fixed background to hold the shapes still.'}</p>
    <form onSubmit={e => {
      e.preventDefault();
      const data = new FormData(e.currentTarget);
      save(() => withSeeds(project, node.id, changes, Number(data.get('fade') ?? 0)));
    }}>
      {(['structure','detail'] as const).map(stage =>
        <SeedControls key={stage} label={stage === 'structure' ? 'Structure' : 'Detail'}
          value={changes[stage] ?? seedEdit(node, stage)}
          change={edit => setChanges({...changes, [stage]: edit})}/>)}
      <p>1842.5 is halfway between seeds 1842 and 1843. Try a step of 1 over 60 frames for a slow change.</p>
      {fixed && <details><summary>Optional image dissolve</summary><label>Frames<input type="number" name="fade" required
        defaultValue={Number(node.ai_seed_fade_frames ?? 0)} min={0} max={4096}/></label>
      <p>Leave at zero for pure noise interpolation.</p></details>}
      <p>Each change runs diffusion. A motion binding overrides its own sequence.</p>
      <button type="submit">Apply seeds</button>
    </form>
  </details>;
}
