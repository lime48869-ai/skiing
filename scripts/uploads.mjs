// Read only. Compare orientation-corrected decoded pixels, including across lossless encodings.
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import sharp from 'sharp';

const seen = new Set();
try {
  for (const file of JSON.parse(readFileSync(0, 'utf8'))) {
    const photo = sharp(file, { failOn: 'warning', limitInputPixels: 100000000 });
    const meta = await photo.metadata();
    if (!['png', 'jpeg', 'webp'].includes(meta.format) || (meta.pages ?? 1) !== 1)
      throw Error('需要单帧 PNG、JPEG 或 WebP');
    const { data, info } = await photo.autoOrient().toColourspace('srgb')
      .flatten({ background: 'white' }).raw().toBuffer({ resolveWithObject: true });
    const key = createHash('sha256').update([info.width, info.height].join('x')).update(data).digest('hex');
    if (seen.has(key)) throw Error('原片解码像素重复，请更换角度');
    seen.add(key);
  }
} catch (err) {
  console.error(err.message);
  process.exitCode = 1;
}
