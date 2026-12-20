import type {Document} from './model.ts';
import type {EffectNode} from './graphEditor.ts';

export type RampKey={time:number;value:number;ease?:'linear'|'smoothstep'|'hold'};
export type RampName='progress'|'ai_mix'|'ai_structure'|'ai_detail'|'ai_prompt_mix';
export type RampPreset='fade'|'detail'|'structure'|'plateau';
export const rampLabels:Record<RampName,string>={
  progress:'Crossfade',ai_mix:'Strength',ai_structure:'Structure',ai_detail:'Detail',ai_prompt_mix:'Prompt blend',
};

export function rampPreset(preset:RampPreset, start:number, duration:number):Partial<Record<RampName,RampKey[]>> {
  if(!Number.isFinite(start)||start<0||!Number.isFinite(duration)||duration<=0)throw Error('Choose a start and a positive duration in seconds.');
  const curve=(values:number[],span=1)=>values.map((value,i):RampKey=>({
    time:start+duration*span*i/(values.length-1),value,ease:'smoothstep',
  }));
  const full=curve([0,1]);
  if(preset==='fade')return {progress:full};
  if(preset==='plateau')return {
    ai_mix:full,ai_structure:curve([.05,.15,.25,.375,.50,.625,.75]),ai_detail:curve([.5,.55,.60,.65,.70,.75,.75]),
  };
  return {ai_mix:full,ai_structure:curve([0,1],preset==='detail'?1:.5),ai_detail:curve([0,1],preset==='detail'?.5:1)};
}

export function keysFor(node:EffectNode,name:RampName):RampKey[]|undefined{
  const ramp=name==='progress'?node.progress_ramp:(node.ai_ramps as Document|undefined)?.[name];
  const keys=(ramp as Document|undefined)?.keys;
  if(!Array.isArray(keys)||!keys.every(k=>k&&typeof k.time==='number'&&typeof k.value==='number'))return undefined;
  return keys;
}

export function withRamps(project:Document,id:string,changes:Partial<Record<RampName,RampKey[]>>):Document {
  const copy=structuredClone(project);
  const node=copy.effect_graph?.nodes.find((n:EffectNode)=>n.id===id);
  if(!node)throw Error('Choose a graph output.');
  for(const [name,keys] of Object.entries(changes)) {
    if(name==='progress'?node.type!=='transition'||node.timing!==undefined:
         node.type!=='ai_redetail'||!['ai_mix','ai_structure','ai_detail','ai_prompt_mix'].includes(name)||node.ai_ramps?.[name]?.timing!==undefined)
      throw Error('Use a compatible node without an existing beat timer.');
    if(name==='ai_prompt_mix'&&keys.length&&!node.rastermoves?.refinement?.options?.prompt_to)
      throw Error('Save the second prompt in Generation and background first.');
    if(keys.length>128||keys.some((k,i)=>!Number.isFinite(k.time)||k.time<0||(i>0&&k.time<=keys[i-1].time)
        ||!Number.isFinite(k.value)||k.value<0||k.value>1||!['linear','smoothstep','hold'].includes(k.ease??'linear')))
      throw Error('Use increasing times, values from 0 to 100% and up to 128 keys.');
    if(name==='progress'){
      if(keys.length)node.progress_ramp={keys:structuredClone(keys)};
      else delete node.progress_ramp;
    }else{
      node.ai_ramps??={};
      if(keys.length)node.ai_ramps[name]={keys:structuredClone(keys)};
      else delete node.ai_ramps[name];
      if(!Object.keys(node.ai_ramps).length)delete node.ai_ramps;
    }
  }
  return copy;
}

export function withGeneration(project:Document,id:string,reference:string,mode:string,prompt:string,promptTo?:string,sampling?:string):Document{
  const copy=structuredClone(project);
  const node=copy.effect_graph?.nodes.find((n:EffectNode)=>n.id===id);
  if(node?.type!=='ai_redetail'||!['frame','plate'].includes(reference)||!['enhance','reimagine'].includes(mode))
    throw Error('Choose valid AI generation settings.');
  if(reference==='frame'&&node.ai_seed_fade_frames)throw Error('Set the background seed crossfade to zero before selecting Each frame.');
  node.ai_reference=reference;
  node.ai_mode=mode;
  if(sampling==='auto')delete node.ai_supersample;
  else if(sampling==='1'||sampling==='2')node.ai_supersample=Number(sampling);
  else if(sampling!==undefined)throw Error('Choose default, 1× or 2× internal rendering.');
  if(mode==='reimagine'){
    const model=node.rastermoves??={};
    if(!prompt.trim())throw Error('Describe the new scene before generating.');
    // Preserve existing refiners and all explicitly authored depth overrides.
    if(!model.refinement){
      model.refinement={refiner:'sd15-tile',offline:true,strict_checksums:true,
        options:{seed:1842,steps:24,guidance:7.5,control_scale:.24,tile:512,overlap:64}};
      model.lod_structure_strength??=.87;
      model.lod_detail_strength??=.42;
      node.ai_promote=0;
    }
    model.refinement.options??={};
    model.refinement.options.prompt=prompt.trim();
    if(promptTo!==undefined){
      const opts=model.refinement.options;
      if(promptTo.trim())opts.prompt_to=promptTo.trim();
      else if(opts.prompt_to){
        if((node.ai_ramps?.ai_prompt_mix||node.ai_prompt_mix!==undefined||opts.prompt_mix||
            copy.effect_graph_controls?.some((c:Document)=>c.node===id&&c.property==='ai_prompt_mix'))&&!opts.negative_prompt_to)
          throw Error('Remove the prompt curve and mix controls before clearing the second prompt.');
        delete opts.prompt_to;
      }
    }
  }
  return copy;
}
