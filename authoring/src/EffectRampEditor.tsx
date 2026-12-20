import {useState} from 'react';
import {SeedEditor} from './SeedEditor.tsx';
import type {Document} from './model.ts';
import type {EffectNode} from './graphEditor.ts';
import {keysFor,rampLabels,rampPreset,withGeneration,withRamps,type RampKey,type RampName,type RampPreset} from './effectRamps.ts';
import './effect-ramp-editor.css';

type Props={project:Document;node:EffectNode;save:(edit:()=>Document)=>void};
const colors={ai_mix:'#f9ce70',ai_structure:'#4ededc',ai_detail:'#e59efa',ai_prompt_mix:'#ff926d',progress:'#4ededc'};
function curve(keys:RampKey[],end:number){
  const x=(k:RampKey)=>k.time/end*300,y=(k:RampKey)=>(1-k.value)*70+4;
  let path='M0 '+y(keys[0])+' H'+x(keys[0]);
  for(let i=1;i<keys.length;i++){
    const a=keys[i-1],b=keys[i],dx=(x(b)-x(a))/3;
    path+=a.ease==='hold'?' H'+x(b)+' V'+y(b):
      a.ease==='smoothstep'?' C'+[x(a)+dx,y(a),x(b)-dx,y(b),x(b),y(b)].join(' '):' L'+x(b)+' '+y(b);
  }
  return path+' H300';
}

function Generation({project,node,save}:Props){
  const model=node.rastermoves as Document|undefined;
  const [mode,setMode]=useState(String(node.ai_mode??'enhance'));
  return <details className="fr-ramp"><summary>Generation and background</summary>
    <form onSubmit={e=>{e.preventDefault();const data=new FormData(e.currentTarget);
      save(()=>withGeneration(project,node.id,String(data.get('reference')),mode,String(data.get('prompt')??''),String(data.get('promptTo')??''),String(data.get('sampling')??'auto')));}}>
      <label>Generation<select value={mode} onChange={e=>setMode(e.target.value)}>
        <option value="enhance">Enhance texture</option><option value="reimagine">Reimagine shapes and colour</option>
      </select></label>
      <label>Internal render resolution<select name="sampling" defaultValue={String(node.ai_supersample??'auto')}>
        <option value="auto">Default (2×)</option>
        <option value="1">1× (faster)</option><option value="2">2× (more detail)</option>
      </select></label>
      <p>2× renders at double width and height, then downsamples to the same canvas. Large canvases can fall back to 1× to stay within the raster budget.</p>
      <label>Reference<select name="reference" defaultValue={String(node.ai_reference??'frame')}>
        <option value="frame">Each frame</option><option value="plate">Fixed background</option>
      </select></label>
      <p>Fixed background keeps the input steady across seed and prompt changes. Use a locked camera and render from the start of the shot.</p>
      {mode==='reimagine'&&<>
        <label>Scene prompt<textarea name="prompt" required rows={3} placeholder="Glowing mushrooms and electric blue ferns"
           defaultValue={String(model?.refinement?.options?.prompt??'')}/></label>
        <label>Second prompt (optional)<textarea name="promptTo" rows={3} placeholder="Sunlit stained glass with red poppies"
           defaultValue={String(model?.refinement?.options?.prompt_to??'')}/></label>
        <p>Apply both prompts, then select Prompt blend below. Each change generates a new image.</p>
        <p>{model?.refinement?'Keeps your existing model and strengths. Per-depth prompts take priority.':
        'Requires local SD 1.5 Tile models. Starts with 87% structure, 42% detail and no source texture promotion.'}</p>
      </>}
      <button type="submit">Apply generation</button>
    </form>
  </details>;
}

export function EffectRampEditor({project,node,save}:Props){
  const ai=node.type==='ai_redetail';
  const names:RampName[]=ai?['ai_mix','ai_structure','ai_detail']:['progress'];
  if(ai&&(node.rastermoves as Document|undefined)?.refinement?.options?.prompt_to)names.push('ai_prompt_mix');
  const [name,setName]=useState<RampName>(names[0]);
  const [start,setStart]=useState('0'),[duration,setDuration]=useState('1');
  const [keys,setKeys]=useState<RampKey[]>(()=>keysFor(node,names[0])??[]);
  const [dirty,setDirty]=useState(false);
  const timed=(field:RampName)=>field==='progress'?!!node.timing:!!(node.ai_ramps as Document|undefined)?.[field]?.timing;
  const preset=(p:RampPreset)=>save(()=>withRamps(project,node.id,rampPreset(p,Number(start),Number(duration))));
  const lines=names.map(field=>({field,points:field===name?keys:keysFor(node,field)??[]}))
    .filter(l=>l.points.length&&l.points.every(k=>Number.isFinite(k.time)&&Number.isFinite(k.value)));
  const end=Math.max(.01,...lines.flatMap(l=>l.points.map(k=>k.time)));
  const edit=(updated:RampKey[])=>{setKeys(updated);setDirty(true)};
  const change=(index:number,data:Partial<RampKey>)=>edit(keys.map((k,i)=>i===index?{...k,...data}:k));
  const display=(v:number)=>Number.isFinite(v)?v:'';
  return <>
    {ai&&<Generation project={project} node={node} save={save}/>}
    {ai&&(node.rastermoves as Document|undefined)?.refinement&&<SeedEditor project={project} node={node} save={save}/>}
    <details className="fr-ramp" open={lines.length>0}>
      <summary>{ai?'Strength, structure and detail':'Crossfade keyframes'}</summary>
      <p>{ai?'Each curve scales its own motion control. 100% uses the full current value.':
        '0% selects the first input. 100% selects the second. Connect the result to an image or mask input. A motion binding on progress takes priority.'}</p>
      {lines.length>0&&<>
        <svg viewBox="0 0 300 78" role="img" aria-label="Keyframe curves from zero to full strength">
          <path d="M0 4H300 M0 39H300 M0 74H300" stroke="#354a60" fill="none"/>
          {lines.map(({field,points})=><path key={field} d={curve(points,end)} stroke={colors[field]} strokeWidth="2" fill="none"/>)}
          {keys.filter(k=>Number.isFinite(k.time)&&Number.isFinite(k.value)).map((k,i)=>
            <circle key={i} cx={k.time/end*300} cy={4+70*(1-k.value)} r="3" fill={colors[name]}/>)}
        </svg>
        <div className="fr-ramp-axis"><span>0 s</span><span>{Number(end.toFixed(4))} s</span></div>
      </>}
      {ai&&<div className="fr-ramp-row">{names.map(field=><button type="button" key={field} aria-pressed={field===name}
        style={{color:colors[field]}} disabled={dirty&&field!==name}
        onClick={()=>{setName(field);setKeys(keysFor(node,field)??[])}}>{rampLabels[field]}</button>)}</div>}
      {timed(name)?<p>The beat timer is active. Edit its keys in the project.</p>:<>
        <form onSubmit={e=>{e.preventDefault();save(()=>withRamps(project,node.id,{[name]:keys}))}}>
          {keys.length>0&&<div className="fr-ramp-key"><span>Seconds</span><span>Percent</span><span>Easing</span></div>}
          {keys.map((key,i)=><div className="fr-ramp-key" key={i}>
            <input type="number" aria-label={'Time '+(i+1)} required min="0" step="any" value={display(key.time)}
              onChange={e=>change(i,{time:e.target.valueAsNumber})}/>
            <input type="number" aria-label={'Percent '+(i+1)} required min="0" max="100" step="any" value={display(Math.round(key.value*1e6)/1e4)}
              onChange={e=>change(i,{value:e.target.valueAsNumber/100})}/>
            <select aria-label={'Easing '+(i+1)} value={key.ease??'linear'} onChange={e=>change(i,{ease:e.target.value as RampKey['ease']})}>
              <option value="smoothstep">Smooth</option><option value="linear">Linear</option><option value="hold">Hold</option>
            </select>
            <button type="button" aria-label={'Remove key '+(i+1)} onClick={()=>edit(keys.filter((_,j)=>j!==i))}>×</button>
          </div>)}
          <div className="fr-ramp-row"><button type="button" disabled={keys.length>=128}
            onClick={()=>edit([...keys,{time:keys.length?keys[keys.length-1].time+1:0,value:keys.length?1:0,ease:'smoothstep'}])}>Add key</button>
            <button disabled={!dirty} type="submit">{keys.length?'Apply curve':'Remove curve'}</button>
            {dirty&&<button type="button" onClick={()=>{setKeys(keysFor(node,name)??[]);setDirty(false)}}>Cancel</button>}</div>
        </form>
        {!(name==='ai_prompt_mix'?timed(name):names.filter(n=>n!=='ai_prompt_mix').some(timed))&&
        <fieldset disabled={dirty}><legend>{name==='ai_prompt_mix'?'Generate between prompts':ai?'Replace the three strength curves':'Set a smooth fade'}</legend>
          <div className="fr-ramp-row"><label>Start (s)<input type="number" min="0" step="any" value={start} onChange={e=>setStart(e.target.value)}/></label>
            <label>Duration (s)<input type="number" min="0" step="any" value={duration} onChange={e=>setDuration(e.target.value)}/></label></div>
          <div className="fr-ramp-row">{name==='ai_prompt_mix'?<>
            <p>0% uses the first prompt. 100% uses the second. Hold both seeds steady to isolate the prompt change.</p>
            <button type="button" onClick={()=>save(()=>withRamps(project,node.id,{
              ai_prompt_mix:rampPreset('fade',Number(start),Number(duration)).progress,
            }))}>Blend prompts</button></>:ai?<><button type="button" onClick={()=>preset('detail')}>Detail first</button>
            <button type="button" onClick={()=>preset('structure')}>Structure first</button>
            <button type="button" onClick={()=>preset('plateau')}>Plateau 75</button></>:
            <button type="button" onClick={()=>preset('fade')}>Fade A to B</button>}</div>
        </fieldset>}
      </>}
    </details>
  </>;
}
