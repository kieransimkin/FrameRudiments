/** SSR checks exercise the real form and graph placement without a browser. */
import {after,before,test} from 'node:test';
import assert from 'node:assert/strict';
import {fileURLToPath} from 'node:url';
import {createElement,type ComponentType} from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {createServer,type ViteDevServer} from 'vite';
import {presetGuides} from '../src/structureGuidance.ts';

let server:ViteDevServer,Panel:ComponentType<any>,Graph:ComponentType<any>;
before(async()=>{
  server=await createServer({configFile:false,root:fileURLToPath(new URL('..',import.meta.url)),logLevel:'error',
    optimizeDeps:{noDiscovery:true,include:[]},server:{middlewareMode:true,hmr:false,ws:false,watch:null}});
  Panel=(await server.ssrLoadModule('/src/StructureGuidanceEditor.tsx')).StructureGuidanceEditor;
  Graph=(await server.ssrLoadModule('/src/EffectGraphEditor.tsx')).EffectGraphEditor;
});
after(async()=>{await server?.close();});
const render=(component:ComponentType<any>,props:Record<string,unknown>)=>renderToStaticMarkup(createElement(component,props));
const callbacks={onValidate(){},onInit(){},onSource(){},onAdd(){},onRewire(){},onInputs(){},onNativeEdit(){return true;},onOutput(){},onRemove(){}};

test('AI source-edge controls have visible labels, bounds and separate timing explanation',()=>{
  const node={id:'print',type:'ai_redetail',rastermoves:{refinement:{refiner:'sd15-tile',
    options:{controlnets:presetGuides('sd15','canny')}}}};
  const markup=render(Panel,{project:{},node,save(){}});
  for(const text of ['Keep source structure','Source edges (Canny)','Guide weight','Start of denoising (%)',
    'End of denoising (%)','Lower edge threshold','Upper edge threshold','structure and detail ramps'])assert.ok(markup.includes(text),text);
  assert.match(markup,/value="canny" selected=""/);
  assert.match(markup,/min="0" max="2" step="any" value="0.75"/);
  assert.match(markup,/min="0" max="100" step="any" value="85"/);
  assert.match(markup,/min="0" max="254" step="1" value="100"/);
  assert.match(markup,/min="1" max="255" step="1" value="200"/);
  assert.match(markup,/Apply structure guidance/);
});

test('each camera graph can reach the guidance panel without changing its source ports',()=>{
  for(const kind of ['viewport_camera','bitmap_camera']){
    const zoom={id:'zoom',type:kind,inputs:['frame'],rastermoves_zoom:{refinement:{refiner:'sdxl-tile',
      options:{controlnets:presetGuides('sdxl','tile-canny')}}}};
    const project={effect_graph:{nodes:[{id:'frame',type:'source'},zoom],output:'zoom'}};
    const markup=render(Graph,{project,validation:{phase:'valid',message:'Native checks passed'},...callbacks});
    assert.match(markup,/Keep source structure/);assert.match(markup,/Source texture · SDXL/);assert.match(markup,/Source edges · SDXL/);
    assert.match(markup,/two ControlNet models/);assert.match(markup,/Connect zoom image input/);
    assert.doesNotMatch(markup,/unsupported effect graph node type|Add mask input|Add layer input/);
    assert.equal([...markup.matchAll(/<form\b/g)].length,[...markup.matchAll(/<\/form>/g)].length);
  }
});

test('custom and absent refiner recipes display an explanation without editable fields',()=>{
  for(const refinement of [undefined,{refiner:'sd15-tile',options:{controlnets:[{model:'sd15-depth'}]}}]){
    const node={id:'print',type:'ai_redetail',rastermoves:{refinement}};
    const markup=render(Panel,{project:{},node,save(){}});
    assert.match(markup,/role="status"/);assert.doesNotMatch(markup,/<select|<input|Apply structure guidance/);
  }
});
