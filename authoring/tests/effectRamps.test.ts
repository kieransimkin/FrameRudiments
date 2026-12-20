import test from 'node:test';
import assert from 'node:assert/strict';
import {withEffectNode,withInitialEffectGraph} from '../src/graphEditor.ts';
import {withGeneration,keysFor,withRamps,rampPreset} from '../src/effectRamps.ts';

function ai(){
  return withEffectNode(withInitialEffectGraph({layers:[]}),'ai_redetail');
}
test('three simultaneous curves preserve other controls and the original project',()=>{
  const initial=ai(),node=initial.effect_graph.nodes[1];
  node.ai_ramps={ai_promote:{keys:[{time:0,value:.2}]}};
  const draft=withRamps(initial,node.id,rampPreset('detail',2,4));
  const n=draft.effect_graph.nodes[1];
  assert.equal(keysFor(n,'ai_structure')?.at(-1)?.time,6);
  assert.equal(keysFor(n,'ai_detail')?.at(-1)?.time,4);
  assert.equal(keysFor(n,'ai_mix')?.at(0)?.value,0);
  assert.deepEqual(n.ai_ramps.ai_promote,node.ai_ramps.ai_promote);
  assert.equal(node.ai_ramps.ai_mix,undefined);
  assert.equal(rampPreset('structure',0,4).ai_structure?.at(-1)?.time,2);
  assert.deepEqual(rampPreset('plateau',0,3).ai_structure?.map(k=>k.value),[.05,.15,.25,.375,.50,.625,.75]);
  assert.deepEqual(rampPreset('plateau',0,3).ai_detail?.map(k=>k.value),[.5,.55,.60,.65,.70,.75,.75]);
  const removed=withRamps(draft,node.id,{ai_detail:[]});
  assert.equal(removed.effect_graph.nodes[1].ai_ramps.ai_detail,undefined);
});
test('crossfade accepts any two outputs and cannot replace beat timing accidentally',()=>{
  const p=withEffectNode(ai(),'transition',['frame','editor-ai_redetail-1']);
  const n=p.effect_graph.nodes[2],keys=rampPreset('fade',.5,.25);
  const next=withRamps(p,n.id,keys);
  assert.equal(n.transition_style,'dissolve');
  assert.equal(keysFor(next.effect_graph.nodes[2],'progress')?.at(-1)?.time,.75);
  assert.throws(()=>withRamps(p,n.id,{progress:[{time:0,value:0},{time:0,value:1}]}));
  assert.throws(()=>rampPreset('fade',1,0));
  assert.throws(()=>withRamps(p,n.id,{ai_structure:[]}));
  n.timing={duration_beats:4};
  assert.throws(()=>withRamps(p,n.id,keys));
  const detail=p.effect_graph.nodes[1];
  detail.ai_ramps={ai_detail:{timing:{duration_beats:2}}};
  assert.throws(()=>withRamps(p,detail.id,rampPreset('detail',0,1)));
});
test('prompted plate is opt-in, offline and retains existing depth settings',()=>{
  const p=ai(),n=p.effect_graph.nodes[1];
  const next=withGeneration(p,n.id,'plate','reimagine','  mosaic  ');
  assert.equal(n.rastermoves.refinement,undefined);
  const fx=next.effect_graph.nodes[1];
  assert.equal(fx.ai_reference,'plate');
  assert.equal(fx.rastermoves.refinement.offline,true);
  assert.equal(fx.rastermoves.refinement.options.prompt,'mosaic');
  assert.equal(fx.rastermoves.lod_structure_strength,.87);
  fx.rastermoves.lod_depth_settings={'1':{detail_strength:.5}};
  const changed=withGeneration(next,n.id,'frame','reimagine','moss');
  assert.equal(changed.effect_graph.nodes[1].rastermoves.lod_depth_settings['1'].detail_strength,.5);
  assert.throws(()=>withGeneration(p,n.id,'plate','reimagine',' '));
});
test('conditioning curve preserves strength curves and both prompts',()=>{
  const p=ai(),id=p.effect_graph.nodes[1].id;
  const prompt={ai_prompt_mix:rampPreset('fade',.5,2).progress};
  assert.throws(()=>withRamps(p,id,prompt));
  const next=withGeneration(p,id,'plate','reimagine','forest','  poppies  ');
  const combined=withRamps(withRamps(next,id,prompt),id,rampPreset('detail',0,1));
  const node=combined.effect_graph.nodes[1];
  assert.equal(node.rastermoves.refinement.options.prompt_to,'poppies');
  assert.equal(keysFor(node,'ai_prompt_mix')?.at(-1)?.time,2.5);
  assert.ok(node.ai_ramps.ai_structure);
  assert.throws(()=>withGeneration(combined,id,'plate','reimagine','forest',''));
});

test('internal sampling override round-trips and auto restores the default',()=>{
  const p=ai(),id=p.effect_graph.nodes[1].id;
  const fast=withGeneration(p,id,'plate','reimagine','forest',undefined,'1');
  assert.equal(fast.effect_graph.nodes[1].ai_supersample,1);
  assert.equal(p.effect_graph.nodes[1].ai_supersample,undefined);
  const unchanged=withGeneration(fast,id,'plate','reimagine','moss');
  assert.equal(unchanged.effect_graph.nodes[1].ai_supersample,1);
  const normal=withGeneration(fast,id,'plate','reimagine','forest',undefined,'auto');
  assert.equal(normal.effect_graph.nodes[1].ai_supersample,undefined);
  assert.throws(()=>withGeneration(p,id,'plate','reimagine','forest',undefined,'3'));
});
