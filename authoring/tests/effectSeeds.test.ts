import test from 'node:test';
import assert from 'node:assert/strict';
import {withEffectNode, withInitialEffectGraph} from '../src/graphEditor.ts';
import {withGeneration} from '../src/effectRamps.ts';
import {seedEdit, withSeeds} from '../src/effectSeeds.ts';

function setup() {
  const p = withEffectNode(withInitialEffectGraph({layers: []}), 'ai_redetail');
  const id = p.effect_graph.nodes[1].id;
  const project = withGeneration(p, id, 'plate', 'reimagine', 'forest');
  return {project, id, node: project.effect_graph.nodes[1]};
}
test('structure and final detail run on independent clocks without changing the model', () => {
  const {project, id, node} = setup();
  const initial = seedEdit(node, 'structure');
  assert.equal(initial.mode, 'inherit');
  assert.equal(initial.start, 1842);
  const edit = withSeeds(project, id, {
    structure: {...initial, mode:'beats', interval: 4, step:-2},
    detail: {...initial, mode:'frames', start: 815},
  }, 12);
  const output = edit.effect_graph.nodes[1];
  assert.equal(node.ai_structure_seed, undefined);
  assert.deepEqual(output.rastermoves, node.rastermoves);
  assert.deepEqual(output.ai_structure_seed_sequence, {every_beats:4, step:-2});
  assert.equal(output.ai_detail_seed, 815);
  assert.deepEqual(output.ai_detail_seed_sequence, {every_frames:1, step:1});
  assert.equal(output.ai_seed_fade_frames, 12);
  assert.throws(() => withGeneration(edit, id, 'frame', 'reimagine', 'forest'));
  const reset = withSeeds(edit, id, {detail:initial}, 0).effect_graph.nodes[1];
  assert.equal(reset.ai_detail_seed_sequence, undefined);
  assert.equal(reset.ai_detail_seed, undefined);
  assert.deepEqual(reset.ai_structure_seed_sequence, output.ai_structure_seed_sequence);
});
test('frame keys round-trip, with a fixed seed for the other stage', () => {
  const {project, id, node} = setup();
  const initial = seedEdit(node, 'detail');
  const keys = '0 1842\n48 1843';
  const output = withSeeds(project, id, {
    structure: {...initial, mode:'fixed'},
    detail: {...initial, mode:'keys', keys},
  }, 0).effect_graph.nodes[1];
  assert.equal(seedEdit(output, 'detail').keys, keys);
  assert.equal(seedEdit(output, 'structure').mode, 'fixed');
  assert.deepEqual(output.ai_detail_seed_sequence.keys, [{frame:0, seed:1842}, {frame:48, seed:1843}]);
});
test('seed editor rejects invalid steps, duplicate frames and precision loss', () => {
  const {project, id, node} = setup();
  const initial = seedEdit(node, 'detail');
  for (const keys of ['','0 -2','2 3\n2 4', '1.3 7', 'oops', '1 9007199254740993']) {
    assert.throws(() => withSeeds(project,id,{detail:{...initial, mode:'keys', keys}}, 0));
  }
  assert.throws(() => withSeeds(project,id,{detail:{...initial, mode:'frames', interval:1.5}},0));
  assert.throws(() => withSeeds(project,id,{detail:{...initial, mode:'beats', step:NaN}},0));
  assert.throws(() => withSeeds(project,id,{structure:{...initial, mode:'fixed', start:NaN}},0));
  assert.throws(() => withSeeds(project,id,{},4097));
});

test('fractional starts, steps and keys preserve seed position on reopen', () => {
  const {project, id, node} = setup();
  const initial = seedEdit(node,'detail');
  const edit = withSeeds(project,id,{
    detail:{...initial, mode:'frames', start:1842.75, step:-.025},
    structure:{...initial, mode:'keys', keys:'0 603.25\n60 604', interpolation:'smoothstep'},
  },0).effect_graph.nodes[1];
  assert.equal(seedEdit(edit,'detail').start,1842.75);
  assert.equal(seedEdit(edit,'detail').step,-.025);
  assert.equal(seedEdit(edit,'detail').interpolation,'linear');
  assert.equal(seedEdit(edit,'structure').keys,'0 603.25\n60 604');
  assert.equal(seedEdit(edit,'structure').interpolation,'smoothstep');
});
