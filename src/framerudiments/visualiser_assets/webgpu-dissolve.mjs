import {createRequire} from 'node:module';
import {readFile, stat, writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';
import {closeButterchurnResources} from './butterchurn-cleanup.mjs';

// The parent owns the process tree. All image bytes come from its private staging.
const [runtime, executablePath, mode, fixturePath, work, profile] = process.argv.slice(2);
let browser, page, scopedProcess, cleaned = false;
try {
  if (!['swiftshader', 'default'].includes(mode)) throw new Error('Unsupported WebGPU launch mode');
  const require = createRequire(join(runtime, 'package.json'));
  if (require('puppeteer-core/package.json').version !== '25.14.0') {
    throw new Error('WebGPU qualification requires the pinned Puppeteer runtime');
  }
  const puppeteer = require('puppeteer-core');
  const {launch, CDP_WEBSOCKET_ENDPOINT_REGEX} = require('@puppeteer/browsers');
  if ((await stat(fixturePath)).size > 16000) throw Error('WebGPU request exceeds its byte limit');
  const fixture = JSON.parse(await readFile(fixturePath, 'utf8'));
  const binary = fixture.input === 'rgba-files-v1';
  const {width = 19, height = 11, cases} = fixture;
  const hasMatte = fixture.matte === true;
  const maxKeys = 8;
  const paramBytes = 80;
  const validCase = row => {
    if (!Array.isArray(row) || row.length !== 8 + maxKeys || !row.every(Number.isFinite)) return false;
    const [progress, shape, feather, x, y, amount, keyCount, softness, ...keys] = row;
    if (!Number.isInteger(shape) || shape < 0 || shape > 15 || progress < 0 || progress > 1 ||
        feather < 0 || feather > 1) return false;
    if (!Number.isInteger(keyCount) || keys.some((key, i) =>
      !Number.isInteger(key) || key < 0 || key > (i < keyCount ? 0xffffff : 0))) return false;
    if (shape >= 12) {
      return hasMatte && x >= -0.5 && x <= 1.5 && y >= 0.1 && y <= 8 &&
        amount >= 0 && amount <= 1 && keyCount >= 1 && keyCount <= maxKeys &&
        softness >= 0 && softness <= 1;
    }
    if (keyCount !== 0 || softness !== 0) return false;
    if (shape >= 8) return hasMatte && x >= -0.5 && x <= 1.5 && y >= 0.1 && y <= 8 && amount === 0;
    return x >= 0 && x <= 1 && y >= 0 && y <= 1 && amount >= 0 && amount <= (shape >= 6 ? 4 : 0);
  };
  if (!Number.isInteger(width) || !Number.isInteger(height) || width < 1 || height < 1 ||
      width > 1920 || height > 1080 || (!binary && (width !== 19 || height !== 11)) ||
      !Array.isArray(cases) || cases.length < 1 || cases.length > 16 ||
      width * height * 4 * cases.length > 32 * 1024 * 1024 || !cases.every(validCase) ||
      ('matte' in fixture && (!binary || !hasMatte)) || hasMatte !== cases.some(row => row[1] >= 8)) {
    throw Error('Invalid bounded transition request');
  }
  const bytes = width * height * 4;
  async function source(side) {
    if (!binary) {
      const values = fixture[side];
      if (!Array.isArray(values) || values.length !== bytes || values.some(v => !Number.isInteger(v) || v < 0 || v > 255)) {
        throw Error('Invalid RGBA8 qualification input');
      }
      return Buffer.from(values);
    }
    const path = join(work, side + '.rgba');
    if ((await stat(path)).size !== bytes) throw Error('Invalid length of staged RGBA8 input');
    const data = await readFile(path);
    if (data.length !== bytes) throw Error('Staged RGBA8 input changed');
    return data;
  }
  const a = (await source('a')).toString('base64');
  const b = (await source('b')).toString('base64');
  const matte = hasMatte ? (await source('matte')).toString('base64') : null;
  const document = join(profile, 'fixture.html');
  await writeFile(document, '<!doctype html><meta http-equiv="Content-Security-Policy" content="default-src \'none\'">');
  // Chromium normalizes the drive letter before exposing a Windows file request.
  const url = pathToFileURL(document).href.replace(/^file:\/\/\/([a-z]):\//, (_, drive) => `file:///${drive.toUpperCase()}:/`);
  const flags = ['--enable-unsafe-webgpu', '--remote-debugging-port=0', '--disable-component-update'];
  if (mode === 'swiftshader') flags.push('--use-webgpu-adapter=swiftshader', '--enable-unsafe-swiftshader');
  scopedProcess = launch({executablePath, env:process.env, detached:false,
    handleSIGINT:false, handleSIGTERM:false, handleSIGHUP:false,
    args:await puppeteer.defaultArgs({headless:true, userDataDir:profile, args:flags})});
  const endpoint = await scopedProcess.waitForLineOutput(CDP_WEBSOCKET_ENDPOINT_REGEX, 15000);
  browser = await puppeteer.connect({browserWSEndpoint:endpoint, protocolTimeout:15000});
  page = await browser.newPage();
  await page.setRequestInterception(true);
  page.on('request', request => request.url() === url ? request.continue() : request.abort());
  await page.goto(url, {waitUntil:'domcontentloaded', timeout:10000});

  const shader = `
    @group(0) @binding(0) var<storage, read> a: array<u32>;
    @group(0) @binding(1) var<storage, read> b: array<u32>;
    @group(0) @binding(2) var<storage, read_write> dest: array<u32>;
    struct Params { width: u32, height: u32, progress: f32, shape: u32, feather: f32, cx: f32, cy: f32,
                    zoomOrTolerance: f32, keyCount: u32, softness: f32, keys0: vec4<u32>, keys1: vec4<u32> };
    @group(0) @binding(3) var<uniform> params: Params;
    ${hasMatte ? '@group(0) @binding(4) var<storage, read> mattePixels: array<u32>;' : ''}
    ${hasMatte ? `fn oklab(rgb: vec3<f32>) -> vec3<f32> {
      let linear = select(pow((rgb + 0.055) / 1.055, vec3<f32>(2.4)), rgb / 12.92, rgb <= vec3<f32>(0.04045));
      let lms = vec3<f32>(dot(linear, vec3<f32>(0.4122214708, 0.5363325363, 0.0514459929)),
                         dot(linear, vec3<f32>(0.2119034982, 0.6806995451, 0.1073969566)),
                         dot(linear, vec3<f32>(0.0883024619, 0.2817188376, 0.6299787005)));
      let root = pow(lms, vec3<f32>(1.0 / 3.0));
      return vec3<f32>(dot(root, vec3<f32>(0.2104542553, 0.7936177850, -0.0040720468)),
                       dot(root, vec3<f32>(1.9779984951, -2.4285922050, 0.4505937099)),
                       dot(root, vec3<f32>(0.0259040371, 0.7827717662, -0.8086757660)));
    }
    fn chromaStrength(mask: vec4<f32>, maskPixel: u32) -> f32 {
      let perceptual = params.shape >= 14u;
      let exact = perceptual && params.zoomOrTolerance == 0.0 && params.softness == 0.0;
      var sampleColour = mask.rgb;
      if (perceptual && !exact) { sampleColour = oklab(mask.rgb); }
      var nearest = 4.0;
      for (var k = 0u; k < params.keyCount; k++) {
        var rgb: u32;
        if (k < 4u) { rgb = params.keys0[k]; } else { rgb = params.keys1[k - 4u]; }
        let keyPixel = ((rgb >> 16u) & 255u) | (rgb & 0xff00u) | ((rgb & 255u) << 16u);
        if (exact) {
          if ((maskPixel & 0xffffffu) == keyPixel) { return mask.a; }
          continue;
        }
        var key = vec3<f32>(f32((rgb >> 16u) & 255u), f32((rgb >> 8u) & 255u), f32(rgb & 255u)) / 255.0;
        if (perceptual) { key = oklab(unpack4x8unorm(keyPixel).rgb); }
        let delta = sampleColour - key;
        let squared = delta * delta;
        let sum = squared.r + squared.g + squared.b;
        nearest = min(nearest, select(sum / 3.0, sum, perceptual));
      }
      if (exact) { return 0.0; }
      let distance = sqrt(nearest);
      var keep = select(0.0, 1.0, distance > params.zoomOrTolerance);
      if (params.softness > 0.0) {
        let t = clamp((distance - params.zoomOrTolerance) / params.softness, 0.0, 1.0);
        keep = t*t*(3.0-2.0*t);
      }
      // The CPU reference rounds the kept alpha to the nearest even byte.
      let scaled = (mask.a * keep) * 255.0;
      let base = floor(scaled);
      let rest = scaled - base;
      let kept = base + select(0.0, 1.0, rest > 0.5 || (rest == 0.5 && (u32(base) & 1u) != 0u));
      return max(0.0, mask.a - kept / 255.0);
    }` : ''}
    fn premultiplied(pos: vec2<i32>, incoming: bool) -> vec4<f32> {
      if (pos.x < 0 || pos.y < 0 || pos.x >= i32(params.width) || pos.y >= i32(params.height)) {
        return vec4<f32>(0.0);
      }
      let i = u32(pos.y)*params.width + u32(pos.x);
      let rgba = unpack4x8unorm(select(a[i], b[i], incoming));
      return vec4<f32>(rgba.rgb*rgba.a, rgba.a);
    }
    fn bilinear(pos: vec2<f32>, incoming: bool) -> vec4<f32> {
      let base = floor(pos);
      let i = vec2<i32>(base);
      let t = pos-base;
      return premultiplied(i, incoming)*((1.0-t.x)*(1.0-t.y)) +
             premultiplied(i+vec2<i32>(1,0), incoming)*(t.x*(1.0-t.y)) +
             premultiplied(i+vec2<i32>(0,1), incoming)*((1.0-t.x)*t.y) +
             premultiplied(i+vec2<i32>(1,1), incoming)*(t.x*t.y);
    }
    @compute @workgroup_size(64) fn dissolve(@builtin(global_invocation_id) gid: vec3<u32>) {
      if (gid.x >= params.width || gid.y >= params.height) { return; }
      let i = gid.y * params.width + gid.x;
      let p = params.progress;
      if (p == 0.0) { dest[i] = a[i]; return; }
      if (p == 1.0) { dest[i] = b[i]; return; }
      if (params.shape == 6u || params.shape == 7u) {
        let size = vec2<f32>(f32(params.width), f32(params.height));
        let center = vec2<f32>(params.cx, params.cy)*size;
        let dx = vec2<f32>(gid.xy) + 0.5 - center;
        let radial = length(dx)/length(max(center, size-center));
        let coordinate = select(radial, 1.0-radial, params.shape == 7u);
        let feather = max(params.feather, 1.0/max(size.x, size.y));
        let t = clamp((p-coordinate)/feather + 0.5, 0.0, 1.0);
        let w = t*t*(3.0-2.0*t);
        let lhs = bilinear(center + dx/(1.0 + params.zoomOrTolerance*p) - 0.5, false);
        let rhs = bilinear(center + dx/(1.0 + params.zoomOrTolerance*(1.0-p)) - 0.5, true);
        let mixed = lhs*(1.0-w) + rhs*w;
        var rgb = vec3<f32>(0.0);
        if (mixed.a > 1e-7) { rgb = mixed.rgb/mixed.a; }
        dest[i] = pack4x8unorm(vec4<f32>(rgb, mixed.a));
        return;
      }
      var weight = p;
      ${hasMatte ? `if (params.shape >= 8u) {
        let maskPixel = mattePixels[i];
        let mask = unpack4x8unorm(maskPixel);
        let luma = mask.r * 0.299 + mask.g * 0.587 + mask.b * 0.114;
        var strength = select(mask.a, luma * mask.a, (params.shape & 1u) == 1u);
        if (params.shape >= 12u) { strength = chromaStrength(mask, maskPixel); }
        if (params.shape == 10u || params.shape == 11u || params.shape == 13u || params.shape == 15u) {
          strength = 1.0 - strength;
        }
        // Matte cases use cx for cutoff and cy for the bounded mask exponent.
        if (params.cy != 1.0) { strength = pow(clamp(strength, 0.0, 1.0), params.cy); }
        if (params.feather > 0.0) {
          let t = clamp((strength-params.cx)/params.feather + 0.5, 0.0, 1.0);
          weight = t*t*(3.0-2.0*t);
        } else {
          weight = select(0.0, 1.0, strength >= params.cx);
        }
      } else ` : ''}
      if (params.shape != 4u) {
        let x = (f32(gid.x) + 0.5) / f32(params.width);
        let y = (f32(gid.y) + 0.5) / f32(params.height);
        var coordinate: f32;
        if (params.shape == 5u) {
          let center = vec2<f32>(params.cx, params.cy);
          let radius = length(max(center, vec2<f32>(1.0)-center));
          coordinate = distance(vec2<f32>(x,y), center) / radius;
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
  if (binary) await page.exposeFunction('stageFrame', async (index, encoded) => {
    if (!Number.isInteger(index) || index < 0 || index >= cases.length || typeof encoded !== 'string' ||
        encoded.length !== Math.ceil(bytes/3)*4) throw Error('Invalid staged WebGPU result');
    const data = Buffer.from(encoded, 'base64');
    if (data.length !== bytes) throw Error('Invalid staged WebGPU byte count');
    await writeFile(join(work, `frame-${index}.rgba`), data, {flag:'wx'});
  });
  const evidence = await page.evaluate(async ({shader,a,b,matte,width,height,cases,mode,binary,bytes,paramBytes}) => {
    if (!navigator.gpu) throw Error('Browser WebGPU is unavailable');
    const adapter = await navigator.gpu.requestAdapter({forceFallbackAdapter:mode === 'swiftshader'});
    if (!adapter) throw Error('Requested WebGPU adapter unavailable');
    const {vendor, architecture, device:deviceId, description, isFallbackAdapter} = adapter.info;
    if (isFallbackAdapter !== (mode === 'swiftshader')) {
      throw Error('WebGPU adapter did not match the explicitly selected fallback policy');
    }
    if (adapter.limits.maxBufferSize < bytes || adapter.limits.maxStorageBufferBindingSize < bytes ||
        adapter.limits.maxStorageBuffersPerShaderStage < (matte === null ? 3 : 4) ||
        adapter.limits.maxComputeWorkgroupsPerDimension < Math.max(Math.ceil(width/64), height)) {
      throw Error('Requested WebGPU adapter cannot admit the image buffers');
    }
    const device = await adapter.requestDevice();
    const buffers = [];
    const make = (size, usage) => {
      const buffer = device.createBuffer({size, usage});
      buffers.push(buffer);
      return buffer;
    };
    try {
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
      const uniform = make(paramBytes, GPUBufferUsage.UNIFORM | GPUBufferUsage.COPY_DST);
      const mask = matte === null ? null : make(bytes, GPUBufferUsage.STORAGE | GPUBufferUsage.COPY_DST);
      const group = device.createBindGroup({layout:pipeline.getBindGroupLayout(0),
        entries:[lhs,rhs,out,uniform,...(mask ? [mask] : [])].map((buffer,binding) => ({binding,resource:{buffer}}))});
      const decode = input => Uint8Array.from(atob(input), c => c.charCodeAt(0));
      device.queue.writeBuffer(lhs,0,decode(a));
      device.queue.writeBuffer(rhs,0,decode(b));
      if (mask) device.queue.writeBuffer(mask,0,decode(matte));
      const params = new DataView(new ArrayBuffer(paramBytes));
      params.setUint32(0,width,true);
      params.setUint32(4,height,true);
      const outputs = [];
      const start = performance.now();
      for (const [index,[value,shape,feather,cx,cy,amount,keyCount,softness,...keys]] of cases.entries()) {
        params.setFloat32(8,value,true);
        params.setUint32(12,shape,true);
        params.setFloat32(16,feather,true);
        params.setFloat32(20,cx,true);
        params.setFloat32(24,cy,true);
        params.setFloat32(28,amount,true);
        params.setUint32(32,keyCount,true);
        params.setFloat32(36,softness,true);
        keys.forEach((key, k) => params.setUint32(48+4*k,key,true));
        device.queue.writeBuffer(uniform,0,params);
        const commands = device.createCommandEncoder();
        const compute = commands.beginComputePass();
        compute.setPipeline(pipeline);
        compute.setBindGroup(0,group);
        compute.dispatchWorkgroups(Math.ceil(width/64), height);
        compute.end();
        commands.copyBufferToBuffer(out,0,readback,0,bytes);
        device.queue.submit([commands.finish()]);
        await readback.mapAsync(GPUMapMode.READ);
        const data = new Uint8Array(readback.getMappedRange()).slice();
        readback.unmap();
        if (binary) {
          const chunks = [];
          for (let offset=0; offset<data.length; offset+=16384) {
            chunks.push(String.fromCharCode(...data.subarray(offset,offset+16384)));
          }
          await window.stageFrame(index,btoa(chunks.join('')));
        } else outputs.push(Array.from(data));
      }
      const error = await device.popErrorScope();
      if (error) throw Error('WebGPU dissolve validation failed');
      return {adapter:{vendor,architecture,device:deviceId,description,isFallbackAdapter},
        ...(binary ? {frame_count:cases.length} : {outputs}),
        logical_buffer_bytes:(mask ? 5 : 4)*bytes+paramBytes, dispatch_readback_ms:performance.now()-start};
    } finally {
      for (const buffer of buffers) buffer.destroy();
      device.destroy();
    }
  }, {shader,a,b,matte,width,height,cases,mode,binary,bytes,paramBytes});
  evidence.browser = await browser.version();
  evidence.node = process.version;
  evidence.cleanup = await closeButterchurnResources({page,browser,scopedProcess,profile});
  cleaned = true;
  process.stdout.write(JSON.stringify(evidence));
} finally {
  if (!cleaned && profile) await closeButterchurnResources({page,browser,scopedProcess,profile});
}