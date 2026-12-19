import {useState} from 'react';
import type {Document} from './model.ts';
import type {EffectNode} from './graphEditor.ts';
import {presetGuides,structureGuidanceFor,withStructureGuidance,type GuidancePreset,type SourceGuide,type StructureGuidance} from './structureGuidance.ts';
import './effect-ramp-editor.css';

type Props={project:Document;node:EffectNode;save:(edit:()=>Document)=>void};
function GuidanceForm({project,node,save,state}:Props&{state:StructureGuidance}){
  const [preset,setPreset]=useState<GuidancePreset>(state.preset==='custom'?'tile':state.preset);
  const [guides,setGuides]=useState<SourceGuide[]>(state.guides);
  const change=(index:number,key:keyof SourceGuide,value:number)=>setGuides(rows=>rows.map((row,i)=>i===index?{...row,[key]:value}:row));
  const shown=(value:number|undefined)=>Number.isFinite(value)?value:'';
  return <details className="fr-ramp"><summary>Keep source structure</summary>
    <p>Guide each AI pass with the edges of its current image. Zoom guides follow the current crop and inherited detail.</p>
    {state.reason?<p role="status">{state.reason}</p>:<form onSubmit={event=>{
      event.preventDefault();save(()=>withStructureGuidance(project,node.id,preset,guides));
    }}>
      <label>Structure guidance<select value={preset} onChange={event=>{
        const choice=event.target.value as GuidancePreset;
        setGuides(presetGuides(state.family!,choice,guides,state.legacyScale));setPreset(choice);
      }}>
        <option value="tile">Existing Tile guidance</option><option value="canny">Source edges (Canny)</option>
        <option value="tile-canny">Tile + source edges</option>
      </select></label>
      <p>{preset==='tile'?'Uses the existing Tile control scale and preserves the current refinement settings.':
        preset==='canny'?'Uses one edge model. Higher guide weight holds outlines more strongly.':
        'Combines texture and edge guides using two ControlNet models, which needs more memory.'}</p>
      {guides.map((guide,index)=><fieldset key={guide.model}><legend>{guide.preprocessor==='canny'?'Source edges':'Source texture'} · {state.family==='sd15'?'SD 1.5':'SDXL'}</legend>
        <label>Guide weight<input type="number" required min="0" max="2" step="any" value={shown(guide.scale)}
          onChange={event=>change(index,'scale',event.target.valueAsNumber)}/></label>
        <div className="fr-ramp-row"><label>Start of denoising (%)<input type="number" required min="0" max="100" step="any" value={shown(guide.start*100)}
          onChange={event=>change(index,'start',event.target.valueAsNumber/100)}/></label>
          <label>End of denoising (%)<input type="number" required min="0" max="100" step="any" value={shown(guide.end*100)}
            onChange={event=>change(index,'end',event.target.valueAsNumber/100)}/></label></div>
        {guide.preprocessor==='canny'&&<div className="fr-ramp-row">
          <label>Lower edge threshold<input type="number" required min="0" max="254" step="1" value={shown(guide.canny_low)}
            onChange={event=>change(index,'canny_low',event.target.valueAsNumber)}/></label>
          <label>Upper edge threshold<input type="number" required min="1" max="255" step="1" value={shown(guide.canny_high)}
            onChange={event=>change(index,'canny_high',event.target.valueAsNumber)}/></label>
        </div>}
      </fieldset>)}
      {preset!=='tile'&&<p>The denoising window applies within each AI pass. The structure and detail ramps still control how much the image changes.
        Install the matching local ControlNet weights and Canny support before rendering.</p>}
      {state.overrides&&<p>This edits the base settings. Existing profiles, timelines and depth-tree overrides keep their own values.</p>}
      <button type="submit">Apply structure guidance</button>
    </form>}
  </details>;
}

export function StructureGuidanceEditor(props:Props){
  const state=structureGuidanceFor(props.node);
  return state?<GuidanceForm key={JSON.stringify(props.node)} {...props} state={state}/>:null;
}
