/** Source-derived guidance only. Native RasterMoves validates and loads the models. */
import type {Document} from './model.ts';
import type {EffectNode} from './graphEditor.ts';

export type GuidancePreset='tile'|'canny'|'tile-canny';
export type GuideFamily='sd15'|'sdxl';
export type SourceGuide={model:string;scale:number;start:number;end:number;preprocessor:'none'|'canny';canny_low?:number;canny_high?:number};
export type StructureGuidance={
  key:'rastermoves'|'rastermoves_zoom';family:GuideFamily|null;preset:GuidancePreset|'custom';
  guides:SourceGuide[];legacyScale:number;reason?:string;overrides:boolean;
};
const object=(value:unknown):value is Document=>value!==null&&typeof value==='object'&&!Array.isArray(value);
const range=(value:unknown,low:number,high:number):value is number=>typeof value==='number'&&Number.isFinite(value)&&value>=low&&value<=high;
const fields=new Set(['model','scale','start','end','preprocessor','canny_low','canny_high']);

function normalizedGuide(value:unknown,family:GuideFamily):SourceGuide {
  if(!object(value)||Object.keys(value).some(key=>!fields.has(key)))throw Error('Keep this custom ControlNet recipe in the project JSON.');
  const {model,scale=1,start=0,end=1,preprocessor='none',canny_low=100,canny_high=200}=value;
  if(![`${family}-tile`,`${family}-canny`].includes(model)||
      preprocessor!==(model===`${family}-canny`?'canny':'none'))
    throw Error('This panel supports source-derived Tile and Canny guides. Keep other guide recipes in the project JSON.');
  if(!range(scale,0,2)||!range(start,0,1)||!range(end,0,1)||start>=end)
    throw Error('Use guide weights from 0 to 2 and an increasing denoising window from 0 to 100%.');
  if(!Number.isInteger(canny_low)||!Number.isInteger(canny_high)||!range(canny_low,0,254)||!range(canny_high,1,255)||canny_low>=canny_high)
    throw Error('Canny thresholds must be increasing whole numbers from 0 to 255.');
  return {...value,model,scale,start,end,preprocessor,...(preprocessor==='canny'?{canny_low,canny_high}:{})};
}

export function structureGuidanceFor(node:EffectNode):StructureGuidance|null {
  const key=node.type==='ai_redetail'?'rastermoves':
    ['viewport_camera','bitmap_camera'].includes(node.type)&&node.rastermoves_zoom!==undefined?'rastermoves_zoom':null;
  if(!key)return null;
  const model=object(node[key])?node[key]:{},refinement=model.refinement;
  const options=object(refinement?.options)?refinement.options:{};
  const family:GuideFamily|null=(refinement?.refiner??'sd15-tile')==='sd15-tile'?'sd15':
    refinement.refiner==='sdxl-tile'?'sdxl':null;
  const result:StructureGuidance={key,family,preset:'tile',guides:[],legacyScale:options.control_scale??.5,
    overrides:!!(model.timeline||model.depth_tree||model.profiles)};
  if(!object(refinement))return {...result,reason:'Add a diffusion refiner to use source guidance. AI detail can enable one in Generation and background.'};
  if(!family)return {...result,preset:'custom',reason:'This refiner uses a custom model family. Its guidance stays in the project JSON.'};
  if(model.profile!==undefined&&model.profile!=='base')
    return {...result,preset:'custom',reason:'A named RasterMoves profile is active. Edit its guidance in the project JSON or select the base profile first.'};
  const selected=options.controlnets;
  if(selected===undefined||Array.isArray(selected)&&selected.length===0)return result;
  if(!Array.isArray(selected))return {...result,preset:'custom',reason:'ControlNet selections must be an ordered list. Correct the project JSON first.'};
  try{
    const guides=selected.map(value=>normalizedGuide(value,family));
    const kinds=guides.map(guide=>guide.model.slice(family.length+1)).join(',');
    // A separately authored Tile selection has independent timing/weight, so keep it intact.
    const preset=kinds==='canny'?'canny':kinds==='tile,canny'?'tile-canny':'custom';
    return {...result,guides,preset,...(preset==='custom'?{reason:'This ordered ControlNet recipe stays in the project JSON. It is preserved unchanged.'}:{})};
  }catch(error){return {...result,preset:'custom',reason:error instanceof Error?error.message:'Keep this guide recipe in the project JSON.'};}
}

export function presetGuides(family:GuideFamily,preset:GuidancePreset,previous:SourceGuide[]=[],legacyScale=.5):SourceGuide[]{
  if(!['tile','canny','tile-canny'].includes(preset))throw Error('Choose a source guidance preset.');
  if(preset==='tile')return [];
  const guide=(kind:'tile'|'canny'):SourceGuide=>structuredClone(previous.find(row=>row.model===`${family}-${kind}`)??{
    model:`${family}-${kind}`,scale:kind==='canny'?.75:range(legacyScale,0,2)?legacyScale:.5,
    start:0,end:kind==='canny'?.85:1,preprocessor:kind==='canny'?'canny':'none',...(kind==='canny'?{canny_low:100,canny_high:200}:{}),
  });
  return preset==='canny'?[guide('canny')]:[guide('tile'),guide('canny')];
}

export function withStructureGuidance(project:Document,id:string,preset:GuidancePreset,guides:SourceGuide[]):Document {
  const copy=structuredClone(project),node=copy.effect_graph?.nodes.find((item:EffectNode)=>item.id===id);
  if(!node)throw Error('Choose an AI detail or zoom node.');
  const state=structureGuidanceFor(node);
  if(!state||state.reason||!state.family)throw Error(state?.reason??'Choose an AI detail or zoom node.');
  const expected=presetGuides(state.family,preset).map(guide=>guide.model);
  if(guides.length!==expected.length||guides.some((guide,i)=>guide.model!==expected[i]))
    throw Error('The guide models must match the selected preset and refiner family.');
  const selected=guides.map(guide=>normalizedGuide(guide,state.family!));
  const options=node[state.key].refinement.options??={};
  if(preset==='tile')delete options.controlnets;
  else options.controlnets=selected;
  return copy;
}
