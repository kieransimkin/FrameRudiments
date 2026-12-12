import {createRequire} from 'node:module';
import {readFile, mkdtemp} from 'node:fs/promises';
import {join} from 'node:path';
import {closeButterchurnResources} from './butterchurn-cleanup.mjs';

// This worker executes only the repository-owned dissolve. Its parent owns the
// process tree and passes one bounded synthetic fixture from private staging.
const [runtime, executablePath, mode, fixturePath, work] = process.argv.slice(2);
let browser, page, scopedProcess, profile;
try {
  if (!['swiftshader', 'default'].includes(mode)) throw new Error('Unsupported WebGPU launch mode');
  const require = createRequire(join(runtime, 'package.json'));
  if (require('puppeteer-core/package.json').version !== '25.14.0') {
    throw new Error('WebGPU qualification requires the pinned Puppeteer runtime');
  }
  const puppeteer = require('puppeteer-core');
  const {launch, CDP_WEBSOCKET_ENDPOINT_REGEX} = require('@puppeteer/browsers');
  const fixture = JSON.parse(await readFile(fixturePath, 'utf8'));
  profile = await mkdtemp(join(work, 'owned-webgpu-'));
  const flags = ['--enable-unsafe-webgpu', '--remote-debugging-port=0'];
  if (mode === 'swiftshader') flags.push('--use-webgpu-adapter=swiftshader', '--enable-unsafe-swiftshader');
  scopedProcess = launch({executablePath, env:process.env, detached:false,
    handleSIGINT:false, handleSIGTERM:false, handleSIGHUP:false,
    args:await puppeteer.defaultArgs({headless:true, userDataDir:profile, args:flags})});
  const endpoint = await scopedProcess.waitForLineOutput(CDP_WEBSOCKET_ENDPOINT_REGEX, 15000);
  browser = await puppeteer.connect({browserWSEndpoint:endpoint, protocolTimeout:15000});
  page = await browser.newPage();
  await page.setRequestInterception(true);
  page.on('request', request => request.url() === 'https://framerudiments.invalid/webgpu'
    ? request.respond({contentType:'text/html', body:'<!doctype html><title>WebGPU dissolve qualification</title>'})
    : request.abort());
  await page.goto('https://framerudiments.invalid/webgpu', {waitUntil:'load', timeout:10000});

  const shader = `
    @group(0) @binding(0) var<storage, read> a: array<u32>;
    @group(0) @binding(1) var<storage, read> b: array<u32>;
    @group(0) @binding(2) var<storage, read_write> dest: array<u32>;
    struct Params { pixels: u32, progress: f32, shape: u32, feather: f32, center: vec2<f32> };
    @group(0) @binding(3) var<uniform> params: Params;
    @compute @workgroup_size(64) fn dissolve(@builtin(global_invocation_id) gid: vec3<u32>) {
      let i = gid.x;
      if (i >= params.pixels) { return; }
      let p = params.progress;
      if (p == 0.0) { dest[i] = a[i]; return; }
      if (p == 1.0) { dest[i] = b[i]; return; }
      var weight = p;
      if (params.shape != 4u) {
        let x = (f32(i % 19u) + 0.5) / 19.0;
        let y = (f32(i / 19u) + 0.5) / 11.0;
        var coordinate: f32;
        if (params.shape == 5u) {
          let radius = length(max(params.center, vec2<f32>(1.0)-params.center));
          coordinate = distance(vec2<f32>(x,y), params.center) / radius;
        } else {
          coordinate = array<f32, 4>(x, 1.0-x, y, 1.0-y)[params.shape];
        }
        if (params.feather > 0.0) {
          let t = clamp((p-coordinate) / params.feather + 0.5, 0.0, 1.0);
          weight = t*t*(3.0-2.0*t);
        } else {
          weight = select(0.0, 1.0, coordinate <= p);
        }
      }
      let x = unpack4x8unorm(a[i]);
      let y = unpack4x8unorm(b[i]);
      let ax = (1.0 - weight) * x.a;
      let ay = weight * y.a;
      let alpha = ax + ay;
      var rgb = vec3<f32>(0.0);
      if (alpha > 0.0) { rgb = (ax * x.rgb + ay * y.rgb) / alpha; }
      dest[i] = pack4x8unorm(vec4<f32>(rgb, alpha));
    }`;
  const evidence = await page.evaluate(async ({shader, fixture, mode}) => {
    if (!navigator.gpu) throw Error('Browser WebGPU is unavailable');
    const adapter = await navigator.gpu.requestAdapter({forceFallbackAdapter:mode === 'swiftshader'});
    if (!adapter) throw Error('Requested WebGPU adapter unavailable');
    const {vendor, architecture, device:deviceId, description, isFallbackAdapter} = adapter.info;
    if (isFallbackAdapter !== (mode === 'swiftshader')) {
      throw Error('WebGPU adapter did not match the explicitly selected fallback policy');
    }
    const device = await adapter.requestDevice();
    const buffers = [];
    const make = (size, usage) => {
      const buffer = device.createBuffer({size, usage});
      buffers.push(buffer);
      return buffer;
    };
    try {
      const {a,b,cases} = fixture;
      const bytes = a.length;
      if (bytes !== 19*11*4 || bytes !== b.length || ![5,7,10].includes(cases.length) || cases.some(
        ([progress,shape,feather,cx,cy]) => !(progress >= 0 && progress <= 1 && Number.isInteger(shape)
          && shape >= 0 && shape <= 5 && feather >= 0 && feather <= 1 && cx >= 0 && cx <= 1 && cy >= 0 && cy <= 1))) {
        throw Error('Invalid bounded transition fixture');
      }
      device.pushErrorScope('validation');
      const module = device.createShaderModule({code:shader});
      if ((await module.getCompilationInfo()).messages.some(message => message.type === 'error')) {
        throw Error('Built-in dissolve WGSL did not compile');
      }
      const pipeline = await device.createComputePipelineAsync({layout:'auto', compute:{module, entryPoint:'dissolve'}});
      const lhs = make(bytes, GPUBufferUsage.STORAGE | GPUBufferUsage.COPY_DST);
      const rhs = make(bytes, GPUBufferUsage.STORAGE | GPUBufferUsage.COPY_DST);
      const out = make(bytes, GPUBufferUsage.STORAGE | GPUBufferUsage.COPY_SRC);
      const readback = make(bytes, GPUBufferUsage.COPY_DST | GPUBufferUsage.MAP_READ);
      const uniform = make(24, GPUBufferUsage.UNIFORM | GPUBufferUsage.COPY_DST);
      const group = device.createBindGroup({layout:pipeline.getBindGroupLayout(0),
        entries:[lhs,rhs,out,uniform].map((buffer,binding) => ({binding,resource:{buffer}}))});
      device.queue.writeBuffer(lhs,0,Uint8Array.from(a));
      device.queue.writeBuffer(rhs,0,Uint8Array.from(b));
      const params = new DataView(new ArrayBuffer(24));
      params.setUint32(0,bytes/4,true);
      const outputs = [];
      const start = performance.now();
      for (const [value,shape,feather,cx,cy] of cases) {
        params.setFloat32(4,value,true);
        params.setUint32(8,shape,true);
        params.setFloat32(12,feather,true);
        params.setFloat32(16,cx,true);
        params.setFloat32(20,cy,true);
        device.queue.writeBuffer(uniform,0,params);
        const commands = device.createCommandEncoder();
        const compute = commands.beginComputePass();
        compute.setPipeline(pipeline);
        compute.setBindGroup(0,group);
        compute.dispatchWorkgroups(Math.ceil(bytes/256));
        compute.end();
        commands.copyBufferToBuffer(out,0,readback,0,bytes);
        device.queue.submit([commands.finish()]);
        await readback.mapAsync(GPUMapMode.READ);
        outputs.push(Array.from(new Uint8Array(readback.getMappedRange())));
        readback.unmap();
      }
      const error = await device.popErrorScope();
      if (error) throw Error('WebGPU dissolve validation failed');
      return {adapter:{vendor,architecture,device:deviceId,description,isFallbackAdapter},
        outputs, logical_buffer_bytes:4*bytes+24, dispatch_readback_ms:performance.now()-start};
    } finally {
      for (const buffer of buffers) buffer.destroy();
      device.destroy();
    }
  }, {shader, fixture, mode});
  evidence.browser = await browser.version();
  evidence.node = process.version;
  evidence.cleanup = await closeButterchurnResources({page,browser,scopedProcess,profile});
  page = browser = scopedProcess = profile = undefined;
  process.stdout.write(JSON.stringify(evidence));
} finally {
  if (profile) await closeButterchurnResources({page,browser,scopedProcess,profile});
}