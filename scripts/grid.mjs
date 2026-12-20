// Assemble already reviewed, matching RGB frames. No image API calls.
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdir, readFile, realpath, writeFile } from 'node:fs/promises';
import { isAbsolute, relative, resolve, sep } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import sharp from 'sharp';

const hash = bytes => createHash('sha256').update(bytes).digest('hex');
const records = async file => JSON.parse((await readFile(file, 'utf8')).replace(/^\uFEFF/, ''));

async function verified(root, python) {
  const ledger = resolve(root, 'accepted.json');
  const shots = await records(ledger);
  const packet = fileURLToPath(new URL('./packet.py', import.meta.url));
  const result = JSON.parse(execFileSync(python,
    [packet, root, resolve(root, 'order.json'), ledger, 'verify'], { encoding: 'utf8' }));
  if (result.status !== 'records_verified' || JSON.stringify(shots) !== JSON.stringify(await records(ledger))) {
    throw Error('审核记录已变化，请重新复核');
  }
  return { shots, series: result.series };
}

export async function arrange(root, shots) {
  root = await realpath(root);
  if (shots.length !== 9) throw Error('缺少格位');
  const frames = [], seen = new Set();
  for (const [i, shot] of shots.toSorted((a, b) => a.slot - b.slot).entries()) {
    if (shot.slot !== i + 1) throw Error('格位不连续');
    const path = await realpath(resolve(root, shot.file));
    const rel = relative(root, path);
    if (isAbsolute(rel) || rel.split(sep)[0] === '..') throw Error('文件越界');
    const bytes = await readFile(path);
    if (hash(bytes) !== shot.sha256) throw Error('入选图已改变');
    const photo = sharp(bytes, { limitInputPixels: 12000000 });
    const m = await photo.metadata();
    if (m.format !== 'png' || m.channels !== 3 || m.space !== 'srgb' || m.depth !== 'uchar' ||
        (m.orientation ?? 1) !== 1 || (m.pages ?? 1) !== 1 || m.width * 4 !== m.height * 3 ||
        (i && frames[0].width !== m.width)) throw Error('需要相同尺寸的正向 3:4 RGB PNG');
    const pixels = await photo.raw().toBuffer();
    const rgb = hash(pixels);
    if (seen.has(rgb)) throw Error('解码后内容重复');
    seen.add(rgb);
    frames.push({ slot: shot.slot, source: shot.sha256, rgb, pixels, width: m.width, height: m.height });
  }
  return frames;
}

export async function compose(frames) {
  const { width, height } = frames[0];
  const unit = Math.max(1, Math.round(width / 360));
  const raw = { width: 3 * width + 6 * unit, height: 3 * height + 8 * unit, channels: 3 };
  const layers = frames.map(({ pixels, slot }) => ({
    input: pixels, raw: { width, height, channels: 3 },
    left: ((slot - 1) % 3) * (width + 3 * unit),
    top: Math.floor((slot - 1) / 3) * (height + 4 * unit)
  }));
  const png = await sharp({ create: { ...raw, background: 'black' } })
    .composite(layers).png().toBuffer();
  const decoded = await sharp(png).removeAlpha().raw().toBuffer({ resolveWithObject: true });
  if (decoded.info.width !== raw.width || decoded.info.height !== raw.height) throw Error('画布尺寸异常');
  for (const [i, { left, top }] of layers.entries()) {
    const tile = await sharp(decoded.data, { raw }).extract({ top, left, width, height }).raw().toBuffer();
    if (hash(tile) !== frames[i].rgb) throw Error('像素复核失败 ' + (i + 1));
  }
  return png;
}

export async function deliver(root, destination, python = 'python') {
  const { shots, series } = await verified(root, python);
  const frames = await arrange(root, shots);
  const png = await compose(frames);
  await mkdir(destination); // Require a new directory. Only a final manifest marks completion.
  const files = [];
  async function save(name, bytes, extra = {}) {
    const path = resolve(destination, name);
    await writeFile(path, bytes, { flag: 'wx' });
    const check = await readFile(path);
    if (!bytes.equals(check)) throw Error('回读失败 ' + name);
    const { width, height } = await sharp(check).metadata();
    files.push({ name, width, height, sha256: hash(bytes), ...extra });
  }
  for (const { slot, pixels, width, height, source, rgb } of frames) {
    const target = Math.max(width, 1536);
    const single = await sharp(pixels, { raw: { width, height, channels: 3 } })
      .resize(target, null, { kernel: 'lanczos3' }).png().toBuffer();
    await save(String(slot).padStart(2, '0') + '.png', single,
      { slot, source, rgb, original: [width, height], resized: target !== width });
  }
  await save('九宫格.png', png, { tilesVerified: frames.length });
  await save('九宫格预览.jpg', await sharp(png).resize(1080).jpeg({ quality: 92, chromaSubsampling: '4:4:4' }).toBuffer());
  await writeFile(resolve(destination, 'manifest.json'), JSON.stringify({ series, files }, null, 2), { flag: 'wx' });
  return files;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const [, , root, output, python] = process.argv;
  if (!root || !output) throw Error('node scripts/grid.mjs ROOT NEW_DIR [PYTHON]');
  console.table((await deliver(root, output, python)).map(({ name, width, height }) => ({ name, width, height })));
}
