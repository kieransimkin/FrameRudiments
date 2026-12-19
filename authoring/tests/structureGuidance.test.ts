import test from 'node:test';
import assert from 'node:assert/strict';
import {inspectEffectGraph,effectInputContract,type EffectNode} from '../src/graphEditor.ts';
import {presetGuides,structureGuidanceFor,withStructureGuidance,type SourceGuide} from '../src/structureGuidance.ts';
import type {Document} from '../src/model.ts';

function fixture(kind='ai_redetail',family='sd15'):Document {
  const key=kind==='ai_redetail'?'rastermoves':'rastermoves_zoom';
  return {effect_graph:{nodes:[{id:'frame',type:'source'},{id:'fx',type:kind,inputs:['frame'],
    [key]:{session:{model:'4x-SPANkendata',offline:true},lod_structure_strength:.05,lod_detail_strength:.75,
      refinement:{refiner:`${family}-tile`,offline:true,options:{seed:1842,steps:24,prompt:'mosaic',control_scale:.24}}},
    ai_structure_seed:1842.25,ai_ramps:{ai_detail:{keys:[{time:0,value:.5},{time:2,value:.75}]}}}],output:'fx'}};
}
const node=(project:Document)=>project.effect_graph.nodes[1] as EffectNode;

test('source edges preserve masks, prompts, fractional seeds, strengths and the original project',()=>{
  const project=fixture(),before=structuredClone(project),n=node(project);
  n.inputs?.push('frame');before.effect_graph.nodes[1].inputs.push('frame');
  const state=structureGuidanceFor(n)!;
  assert.equal(state.preset,'tile');assert.equal(state.reason,undefined);
  const next=withStructureGuidance(project,'fx','canny',presetGuides('sd15','canny'));
  assert.deepEqual(project,before);
  assert.deepEqual(next.effect_graph.nodes[1].rastermoves.refinement.options.controlnets,[{
    model:'sd15-canny',preprocessor:'canny',scale:.75,start:0,end:.85,canny_low:100,canny_high:200,
  }]);
  delete next.effect_graph.nodes[1].rastermoves.refinement.options.controlnets;
  assert.deepEqual(next,before);
  assert.deepEqual(effectInputContract(n).roles,['image','mask']);
});

test('both camera kinds remain unary and can edit their existing zoom recipe',()=>{
  for(const kind of ['viewport_camera','bitmap_camera']){
    const project=fixture(kind,'sdxl'),n=node(project),state=structureGuidanceFor(n)!;
    n.bitmap_manifest='pyramid/scene.dzi';n.bitmap_manifest_sha256='a'.repeat(64);
    n.field_camera_timeline={keyframes:[{at:0,zoom:1},{at:4,zoom:64}]};
    assert.equal(inspectEffectGraph(project)?.nodes[1].type,kind);
    assert.equal(effectInputContract(n).min,1);assert.equal(effectInputContract(n).max,1);
    const next=withStructureGuidance(project,n.id,'tile-canny',presetGuides('sdxl','tile-canny',[],state.legacyScale));
    const zoom=next.effect_graph.nodes[1];
    assert.equal(zoom.bitmap_manifest,n.bitmap_manifest);assert.equal(zoom.bitmap_manifest_sha256,n.bitmap_manifest_sha256);
    assert.deepEqual(zoom.field_camera_timeline,n.field_camera_timeline);
    assert.deepEqual(zoom.rastermoves_zoom.refinement.options.controlnets.map((g:SourceGuide)=>[g.model,g.scale]),
      [['sdxl-tile',.24],['sdxl-canny',.75]]);
    assert.equal(zoom.rastermoves,undefined);
    n.inputs=[];assert.throws(()=>inspectEffectGraph(project),/port count requires 1/);
    n.inputs=['frame','frame'];assert.throws(()=>inspectEffectGraph(project),/port count requires 1/);
  }
});

test('returning to existing Tile restores preserved control_scale without changing other options',()=>{
  const project=fixture(),guided=withStructureGuidance(project,'fx','tile-canny',presetGuides('sd15','tile-canny'));
  const restored=withStructureGuidance(guided,'fx','tile',[]);
  assert.deepEqual(restored,project);
  assert.equal(guided.effect_graph.nodes[1].rastermoves.refinement.options.controlnets.length,2);
  assert.equal(restored.effect_graph.nodes[1].rastermoves.refinement.options.control_scale,.24);
});

test('preset changes keep authored edge settings and create independent Tile settings',()=>{
  const guides=presetGuides('sd15','canny');
  Object.assign(guides[0],{scale:1.2,start:.1,end:.7,canny_low:40,canny_high:150});
  const next=presetGuides('sd15','tile-canny',guides,.3);
  assert.deepEqual(next[1],guides[0]);assert.notEqual(next[1],guides[0]);
  assert.deepEqual(next[0],{model:'sd15-tile',scale:.3,start:0,end:1,preprocessor:'none'});
  assert.equal(presetGuides('sdxl','tile-canny')[0].scale,.5);
  assert.equal(presetGuides('sdxl','tile-canny',[],5)[0].scale,.5);
});

test('custom ordered recipes, semantic maps, families and selected profiles cannot be overwritten by the form',()=>{
  const cases=[
    {controlnets:[{model:'sd15-depth',preprocessor:'none'}]},
    {controlnets:[{model:'sd15-canny',preprocessor:'none'}]},
    {controlnets:[{model:'sd15-tile'}]},
    {controlnets:[...presetGuides('sd15','canny'),{model:'sd15-tile'}]},
    {controlnets:[{...presetGuides('sd15','canny')[0],custom_hint:true}]},
    {controlnets:'sd15-canny'},
  ];
  for(const options of cases){
    const project=fixture();Object.assign(project.effect_graph.nodes[1].rastermoves.refinement.options,options);
    const before=structuredClone(project),state=structureGuidanceFor(node(project))!;
    assert.equal(state.preset,'custom');assert.ok(state.reason);
    assert.throws(()=>withStructureGuidance(project,'fx','canny',presetGuides('sd15','canny')));
    assert.deepEqual(project,before);
  }
  const custom=fixture('ai_redetail','custom');assert.ok(structureGuidanceFor(node(custom))?.reason);
  const selected=fixture('viewport_camera');selected.effect_graph.nodes[1].rastermoves_zoom.profile='ink';
  assert.match(structureGuidanceFor(node(selected))!.reason!,/named RasterMoves profile/);
  assert.throws(()=>withStructureGuidance(selected,'fx','tile',[]),/named RasterMoves profile/);
});

test('invalid weights, timing, thresholds and mismatched families fail atomically',()=>{
  const project=fixture(),before=structuredClone(project),guide=presetGuides('sd15','canny')[0];
  for(const values of [{scale:-1},{scale:2.1},{scale:NaN},{start:-.1},{start:.9,end:.8},{end:Infinity},
      {canny_low:200,canny_high:100},{canny_low:1.1},{canny_high:256},{canny_low:NaN}])
    assert.throws(()=>withStructureGuidance(project,'fx','canny',[{...guide,...values}]));
  assert.throws(()=>withStructureGuidance(project,'fx','canny',presetGuides('sdxl','canny')),/family/);
  assert.throws(()=>withStructureGuidance(project,'fx','tile-canny',[guide]),/preset/);
  assert.throws(()=>withStructureGuidance(project,'missing','tile',[]),/Choose/);
  assert.deepEqual(project,before);
});

test('missing refiners and non-AI nodes never gain an implicit model dependency',()=>{
  const project=fixture();delete project.effect_graph.nodes[1].rastermoves.refinement;
  assert.match(structureGuidanceFor(node(project))!.reason!,/Add a diffusion refiner/);
  assert.throws(()=>withStructureGuidance(project,'fx','canny',presetGuides('sd15','canny')),/Add a diffusion refiner/);
  assert.equal(structureGuidanceFor({id:'x',type:'opacity'}),null);
  assert.equal(structureGuidanceFor({id:'x',type:'viewport_camera'}),null);
});

test('base edits preserve authored profiles, depth-tree branches and timelines',()=>{
  const project=fixture('viewport_camera'),model=project.effect_graph.nodes[1].rastermoves_zoom;
  model.profiles={ink:{refinement:{options:{controlnets:presetGuides('sd15','canny')}}}};
  model.depth_tree={keys:[{at:3,model:{refinement:{options:{steps:30}}}}]};
  model.timeline={keys:[{at:1,value:.3}]};
  assert.equal(structureGuidanceFor(node(project))!.overrides,true);
  const next=withStructureGuidance(project,'fx','canny',presetGuides('sd15','canny'));
  const changed=next.effect_graph.nodes[1].rastermoves_zoom;
  assert.deepEqual(changed.profiles,model.profiles);assert.deepEqual(changed.depth_tree,model.depth_tree);
  assert.deepEqual(changed.timeline,model.timeline);
});
