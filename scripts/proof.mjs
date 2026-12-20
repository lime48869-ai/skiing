// Offline 3:4 proof export (minimum 4K floor, preserves native >4K without downscaling).
// Texture synthesis, if any, is an external step.
import sharp from 'sharp';
import {readFile, writeFile, mkdir} from 'node:fs/promises';
import {resolve, join} from 'node:path';
import {createHash} from 'node:crypto';
import {pathToFileURL} from 'node:url';

const hash = data => createHash('sha256').update(data).digest('hex');
export const MIN_SHORT = 2880;
export const MIN_LONG = 3840;
export const MAX_SHORT = 8192;
const MAX_INPUT_PIXELS = 100000000;
const raw = (width, height) => ({width, height, channels: 3});
const save = (path, data) => writeFile(path, data, {flag:'wx'});
const png = (data, width, height) => sharp(data, {raw:raw(width,height), limitInputPixels:MAX_INPUT_PIXELS}).png().toBuffer();

function checkBox(box, width, height) {
  if (!Array.isArray(box) || box.length !== 4 || !box.every(Number.isInteger))
    throw Error('Expected [left,top,width,height] in source pixels');
  const [x,y,w,h] = box;
  if (x < 0 || y < 0 || w < 1 || h < 1 || x+w > width || y+h > height)
    throw Error('Out of bounds');
}
function scaleBox(box, width, height, targetW, targetH) {
  checkBox(box,width,height);
  const [x,y,w,h] = box, left = Math.floor(x*targetW/width), top = Math.floor(y*targetH/height);
  return [left,top,Math.ceil((x+w)*targetW/width)-left,Math.ceil((y+h)*targetH/height)-top];
}
function intersects([x,y,w,h],[a,b,c,d],pad=0) {
  return x < a+c+pad && x+w > a-pad && y < b+d+pad && y+h > b-pad;
}

export async function prepare(input, config, dir) {
  const src = await readFile(input);
  if (config.approved !== true || hash(src) !== config.sha256)
    throw Error('Missing approval or different proof');
  const minShort = config.min_short ?? MIN_SHORT;
  if (!Number.isInteger(minShort) || minShort < MIN_SHORT || minShort > MAX_SHORT || minShort % 3 !== 0)
    throw Error('min_short must be an integer in 2880..8192 divisible by 3');
  const {width,height,format,hasAlpha,orientation} = await sharp(src, {limitInputPixels:MAX_INPUT_PIXELS}).metadata();
  if (width*4 !== height*3 || format !== 'png' || hasAlpha || (orientation && orientation!==1)
      || width > MAX_SHORT || width < 720)
    throw Error(`Use upright 3:4 opaque RGB proof PNG, width 720..${MAX_SHORT}`);
  // Preserve native resolution whenever input already meets or exceeds the >=4K floor.
  const targetW = Math.max(width, minShort);
  const targetH = (targetW * 4) / 3;
  const pad = Math.max(48, Math.round(48 * targetW / MIN_SHORT));
  const maxTile = Math.round(1536 * targetW / MIN_SHORT);
  const face = scaleBox(config.face,width,height,targetW,targetH);
  const tile = scaleBox(config.tile,width,height,targetW,targetH);
  const [left,top,w,h] = tile;
  if (face[2] < 96 || face[3] < 96 || w < 192 || h < 192 || w > maxTile || h > maxTile ||
      intersects(face,tile,pad)) throw Error('Unsafe face or tile geometry');
  const pipeline = sharp(src, {limitInputPixels:MAX_INPUT_PIXELS});
  const resampled = targetW !== width;
  const baseline = await (resampled ? pipeline.resize(targetW,targetH,{kernel:'lanczos3'}) : pipeline)
    .toColourspace('srgb').png().toBuffer();
  const crop = await sharp(baseline, {limitInputPixels:MAX_INPUT_PIXELS})
    .extract({left,top,width:w,height:h}).png().toBuffer();
  await mkdir(dir);
  await save(join(dir,'base.png'),baseline);
  await save(join(dir,'tile.png'),crop);
  const manifest = {
    input:hash(src),
    nativeWidth:width, nativeHeight:height,
    width:targetW, height:targetH,
    resampled,
    native4k: height >= MIN_LONG,
    meets4kMinimum: targetH >= MIN_LONG,
    face, tile,
    base:hash(baseline), crop:hash(crop),
    method: resampled ? 'Lanczos3 resampling to >=4K minimum' : 'Native resolution preserved (>=4K)',
    pad
  };
  await save(join(dir,'manifest.json'),JSON.stringify(manifest,null,2));
  return manifest;
}

// Compare coarse RGB blocks; passing is not proof of alignment or of image quality.
async function grid(data,w,h) {
  return sharp(data,{raw:raw(w,h),limitInputPixels:MAX_INPUT_PIXELS}).resize(16,16,{fit:'fill'}).raw().toBuffer();
}
export async function blend(original, candidate, w, h) {
  const [a,b] = await Promise.all([grid(original,w,h),grid(candidate,w,h)]);
  let total=0, peak=0;
  for (let i=0; i<a.length; i++) {
    const delta=Math.abs(a[i]-b[i]);
    total+=delta;
    peak=Math.max(peak,delta);
  }
  const mean=total/a.length;
  const stats={mean,peak,margin:Math.min(96,Math.floor(Math.min(w,h)/6))};
  if (mean>10 || peak>45) return {pixels:original,status:'fallback-drift',stats};
  const blur = buf => sharp(buf,{raw:raw(w,h),limitInputPixels:MAX_INPUT_PIXELS}).blur(1.6).raw().toBuffer();
  const [baseLow, newLow] = await Promise.all([blur(original),blur(candidate)]);
  const pixels = Buffer.from(original);
  for (let y=0;y<h;y++) for (let x=0;x<w;x++) {
    const t=Math.min(1,Math.min(x,y,w-1-x,h-1-y)/stats.margin);
    const i=3*(y*w+x);
    let lum=0;
    for(let c=0;c<3;c++)
      lum += [0.2126,0.7152,0.0722][c]*(candidate[i+c]-newLow[i+c]);
    // Keep original outlines. Inject only a bounded luminance detail, feather to zero.
    const edge=Math.abs(original[i+1]-baseLow[i+1]);
    const weight=0.58*t*t*(3-2*t)*Math.max(0,1-edge/15);
    const delta=Math.round(weight*Math.max(-12,Math.min(12,lum)));
    for(let c=0;c<3;c++) pixels[i+c]=Math.min(255,Math.max(0,original[i+c]+delta));
  }
  return {pixels,status:'candidate-review-required',stats};
}
export async function finish(dir, candidatePath, dest) {
  const m = JSON.parse(await readFile(join(dir,'manifest.json'),'utf8'));
  const W = m.width, H = m.height, pad = m.pad ?? 48;
  if (!Number.isInteger(W) || !Number.isInteger(H) || W < MIN_SHORT || W > MAX_SHORT || W * 4 !== H * 3)
    throw Error('Invalid manifest dimensions (requires 3:4 with width >= 2880)');
  const base=await readFile(join(dir,'base.png'));
  const crop=await readFile(join(dir,'tile.png'));
  if (hash(base)!==m.base || hash(crop)!==m.crop) throw Error('Changed input');
  checkBox(m.face,W,H);
  checkBox(m.tile,W,H);
  if (intersects(m.face,m.tile,pad)) throw Error('Protected region');
  const [left,top,w,h]=m.tile;
  const data=await sharp(base,{limitInputPixels:MAX_INPUT_PIXELS}).raw().toBuffer();
  const original=await sharp(crop,{limitInputPixels:MAX_INPUT_PIXELS}).raw().toBuffer();
  const source=await readFile(candidatePath);
  const meta=await sharp(source,{limitInputPixels:MAX_INPUT_PIXELS}).metadata();
  let result={pixels:original,status:'fallback-geometry',stats:{}};
  if (!meta.hasAlpha && (!meta.orientation || meta.orientation===1) &&
      Math.abs(meta.width*h/(meta.height*w)-1)<0.015) {
    const candidate=await sharp(source,{limitInputPixels:MAX_INPUT_PIXELS}).resize(w,h,{fit:'fill'}).toColourspace('srgb').raw().toBuffer();
    result=await blend(original,candidate,w,h);
  }
  const out=Buffer.from(data);
  for(let y=0;y<h;y++) result.pixels.copy(out,((top+y)*W+left)*3,y*w*3,(y+1)*w*3);
  const encoded=await png(out,W,H);
  const check=await sharp(encoded,{limitInputPixels:MAX_INPUT_PIXELS}).raw().toBuffer();
  const [fx,fy,fw,fh]=m.face;
  let changed=0, outside=0, face=0, boundary=0, maxDelta=0;
  for (let y=0;y<H;y++) for(let x=0;x<W;x++){
    const p=3*(W*y+x);
    const d=Math.max(Math.abs(check[p]-data[p]),Math.abs(check[p+1]-data[p+1]),Math.abs(check[p+2]-data[p+2]));
    if(!d) continue;
    changed++;
    maxDelta=Math.max(d,maxDelta);
    if(x<left || x>=left+w || y<top || y>=top+h) outside++;
    if(x===left || x===left+w-1 || y===top || y===top+h-1) boundary++;
    if(x>=fx && x<fx+fw && y>=fy && y<fy+fh) face++;
  }
  if(outside || face || boundary || maxDelta>7) throw Error('Invariant failed');
  const report={...m,candidate:hash(source),status:result.status,stats:result.stats,
    changed,outside,faceChanged:face,boundaryChanged:boundary,maxDelta,output:hash(encoded),
    detail:'bounded luma residual only if candidate admitted',requiresVisualReview:true};
  await mkdir(dest);
  await save(join(dest,'proof.png'),encoded);
  await save(join(dest,'detail.png'),await png(result.pixels,w,h));
  await save(join(dest,'report.json'),JSON.stringify(report,null,2));
  return report;
}

if (process.argv[1] && import.meta.url===pathToFileURL(resolve(process.argv[1])).href) {
  const [, ,op,src,arg,dest] = process.argv;
  if (op==='prepare' && dest) console.log(await prepare(src,JSON.parse((await readFile(arg,'utf8')).replace(/^\uFEFF/,'')),dest));
  else if (op==='finish' && dest) console.log(await finish(src,arg,dest));
  else throw Error('prepare sample.png review.json newDir | finish dir texture.png newDir');
}
