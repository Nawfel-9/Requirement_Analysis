/** Small helpers that turn data into SVG paths. */
export type Box = { x: number; y: number; w: number; h: number; lo?: number; hi: number };
const r = (v: number) => Math.round(v * 10) / 10;
export const px = (b: Box, i: number, n: number) => r(b.x + (b.w * i) / (n - 1));
export const py = (b: Box, v: number) => r(b.y + b.h - (b.h * (v - (b.lo ?? 0))) / (b.hi - (b.lo ?? 0)));
export const line = (d: number[], b: Box) => 'M' + d.map((v, i) => `${px(b, i, d.length)} ${py(b, v)}`).join('L');
export const area = (d: number[], b: Box) => `${line(d, b)}L${r(b.x + b.w)} ${r(b.y + b.h)}L${b.x} ${r(b.y + b.h)}Z`;
export const band = (lo: number[], hi: number[], b: Box) =>
  line(hi, b) + 'L' + lo.map((v, i) => `${px(b, i, lo.length)} ${py(b, v)}`).reverse().join('L') + 'Z';
export const every = (d: number[], k: number) => d.filter((_, i) => i % k === 0);
