import {test} from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,readFile,writeFile,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {createHash} from 'node:crypto';
import sharp from 'sharp';
import {blend,prepare,finish} from './proof.mjs';

test('block sharp changes even when sizes match',async()=>{
  const base=Buffer.alloc(256*256*3,160);
  const bad=Buffer.alloc(base.length,161);
  bad.fill(0,0,256*3*32);
  const r=await blend(base,bad,256,256);
  assert.equal(r.status,'fallback-drift');
  assert.deepEqual(r.pixels,base);
});

test('end to end masked residual, approval guards and geometry rollback', async t=>{
  const root=await mkdtemp(join(tmpdir(),'skiing-test-'));
  t.after(()=>rm(root,{recursive:true,force:true}));
  const src=join(root,'input.png'), dir=join(root,'base'), patch=join(root,'patch.png');
  const fixture=await sharp({create:{width:720,height:960,channels:3,
    background:{r:164,g:164,b:164}}}).png().toBuffer();
  await writeFile(src,fixture);
  const cfg={sha256:createHash('sha256').update(fixture).digest('hex'),
    face:[125,80,200,170],tile:[300,600,128,128],approved:true};
  for (const update of [{approved:false},{sha256:'wrong'},{tile:[100,100,220,220]},
                         {tile:[322,250,128,128]},{tile:[700,0,90,90]}])
    await assert.rejects(prepare(src,{...cfg,...update},dir));
  await prepare(src,cfg,dir);
  const bytes=Buffer.alloc(512*512*3);
  for(let k=0;k<bytes.length;k++) bytes[k]=Math.floor(k/3)%2 ? 171 : 157;
  await sharp(bytes,{raw:{width:512,height:512,channels:3}}).png().toFile(patch);
  const report=await finish(dir,patch,join(root,'pass'));
  assert.ok(report.changed>0 && report.maxDelta<=7);
  assert.deepEqual([report.faceChanged,report.boundaryChanged,report.outside],[0,0,0]);
  const fallback=await finish(dir,src,join(root,'fallback'));
  assert.equal(fallback.status,'fallback-geometry');
  assert.equal(fallback.changed,0);
  await assert.rejects(prepare(src,cfg,dir));
  const crop=join(dir,'tile.png');
  await writeFile(crop,(await readFile(crop)).subarray(0,40));
  await assert.rejects(finish(dir,patch,join(root,'bad')),/Changed input/);
});

test('preserve native >4K resolution without downscaling and enforce >=4K minimum', async t => {
  const root = await mkdtemp(join(tmpdir(), 'skiing-4kplus-'));
  t.after(() => rm(root, { recursive: true, force: true }));
  const src = join(root, 'native_over_4k.png');
  const dir = join(root, 'stage2');
  const patch = join(root, 'patch.png');
  // 3072x4096 is > 2880x3840 (previously rejected by hardcoded W=2880)
  const fixture = await sharp({
    create: { width: 3072, height: 4096, channels: 3, background: { r: 150, g: 150, b: 150 } }
  }).png().toBuffer();
  await writeFile(src, fixture);
  const cfg = {
    sha256: createHash('sha256').update(fixture).digest('hex'),
    face: [600, 400, 600, 600],
    tile: [1400, 2200, 512, 512],
    approved: true
  };
  await assert.rejects(prepare(src, { ...cfg, min_short: 2400 }, join(root, 'badmin')), /min_short/);
  const manifest = await prepare(src, cfg, dir);
  assert.equal(manifest.width, 3072);
  assert.equal(manifest.height, 4096);
  assert.equal(manifest.resampled, false);
  assert.equal(manifest.native4k, true);
  assert.equal(manifest.meets4kMinimum, true);
  const bytes = Buffer.alloc(512 * 512 * 3);
  for (let k = 0; k < bytes.length; k++) bytes[k] = Math.floor(k / 3) % 2 ? 157 : 143;
  await sharp(bytes, { raw: { width: 512, height: 512, channels: 3 } }).png().toFile(patch);
  const report = await finish(dir, patch, join(root, 'stage3'));
  assert.equal(report.width, 3072);
  assert.equal(report.height, 4096);
  assert.deepEqual([report.faceChanged, report.boundaryChanged, report.outside], [0, 0, 0]);
});
