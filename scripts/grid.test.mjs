import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import sharp from 'sharp';
import { arrange, compose } from './grid.mjs';

async function setup(t) {
  const root = await mkdtemp(join(tmpdir(), 'ski-grid-'));
  t.after(() => rm(root, { recursive: true, force: true }));
  const shots = [];
  async function make(slot, width = 12, red = slot) {
    const file = slot + '.png';
    const bytes = await sharp({ create: { width, height: 16, channels: 3,
      background: { r: red, g: 20, b: 42 } } }).png().toBuffer();
    await writeFile(join(root, file), bytes);
    return { slot, file, sha256: createHash('sha256').update(bytes).digest('hex') };
  }
  for (const slot of [5, 1, 2, 3, 4, 6, 7, 8, 9]) shots.push(await make(slot));
  return { root, shots, make };
}

test('approved center first, row-major output with black inner seams', async t => {
  const { root, shots } = await setup(t);
  const png = await compose(await arrange(root, shots));
  const { data, info } = await sharp(png).removeAlpha().raw().toBuffer({ resolveWithObject: true });
  assert.deepEqual([info.width, info.height], [42, 56]);
  for (let y = 0; y < info.height; y++) {
    for (let x = 0; x < info.width; x++) {
      const seam = x % 15 >= 12 || y % 20 >= 16;
      const slot = 1 + Math.floor(y / 20) * 3 + Math.floor(x / 15);
      assert.equal(data[3 * (y * info.width + x)], seam ? 0 : slot);
    }
  }
});

test('reject missing, duplicate, replaced, wrongly shaped and repeated frames', async t => {
  const { root, shots, make } = await setup(t);
  await assert.rejects(arrange(root, shots.slice(1)), /缺少/);
  await assert.rejects(arrange(root, shots.with(8, shots[0])), /格位/);
  await assert.rejects(arrange(root, shots.with(8, { ...shots[8], sha256: '' })), /改变/);
  await assert.rejects(arrange(root, shots.with(8, await make(9, 16))), /RGB/);
  await assert.rejects(arrange(root, shots.with(8, await make(9, 12, 1))), /重复/);
});
