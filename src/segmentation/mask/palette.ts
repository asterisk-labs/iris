/**
 * Mask colours and rendering to RGBA, as the legacy
 * get_current_mask_and_colours / reload_hidden_mask did.
 *
 *   final  - every labelled pixel in its class colour, unlabelled ones transparent
 *   user   - only user-painted pixels, in the class's user_colour if set
 *   errors - test pixels: green where correct, red where wrong
 */

import type { ClassConfig } from '../../types/iris';
import type { DirtyRect, MaskDocument } from './MaskDocument';

export type MaskType = 'final' | 'user' | 'errors';
export type RGBA = [number, number, number, number];

const TRANSPARENT: RGBA = [255, 255, 255, 0];
const ERROR_COLOURS: RGBA[] = [TRANSPARENT, [0, 255, 0, 70], [255, 70, 70, 255]];

/** Colour of each class id, for the final and user views. */
function classColours(classes: ClassConfig[], user: boolean): RGBA[] {
  return classes.map(c => (user && c.user_colour ? c.user_colour : c.colour));
}

const LITTLE_ENDIAN = new Uint8Array(new Uint32Array([1]).buffer)[0] === 1;

/** One RGBA colour as the 32-bit word that writes its bytes in that order */
const pack = (c: RGBA) => ((c[3] << 24) | (c[2] << 16) | (c[1] << 8) | c[0]) >>> 0;

/**
 * Write the RGBA pixels of `rect` into `out` (length rect.width *
 * rect.height * 4, row-major), e.g. an ImageData's data.
 * Class ids without a colour are drawn transparent.
 *
 * Writes one 32-bit word per pixel from a table of the 256 possible
 * values: a 1024 x 1024 mask took 49 ms a byte at a time and is redrawn
 * on every step through the dates of a time series.
 */
export function renderMaskRect(
  doc: MaskDocument,
  maskType: MaskType,
  classes: ClassConfig[],
  rect: DirtyRect,
  out: Uint8ClampedArray,
): void {
  const colours = maskType === 'errors' ? ERROR_COLOURS : classColours(classes, maskType === 'user');
  const source = maskType === 'errors' ? doc.errors : doc.final;
  const userOnly = maskType === 'user';
  const w = doc.width;
  const n = rect.width * rect.height;
  if (!LITTLE_ENDIAN || out.byteOffset % 4 !== 0 || out.buffer.byteLength - out.byteOffset < 4 * n) {
    renderBytes(doc, colours, source, userOnly, rect, out);
    return;
  }
  const table = new Uint32Array(256).fill(pack(TRANSPARENT));
  colours.forEach((c, i) => { if (i < 256 && c) table[i] = pack(c); });
  const transparent = pack(TRANSPARENT);
  const words = new Uint32Array(out.buffer, out.byteOffset, n);
  const user = doc.user;
  let o = 0;
  for (let y = rect.y; y < rect.y + rect.height; y++) {
    let i = y * w + rect.x;
    const end = i + rect.width;
    if (userOnly) {
      for (; i < end; i++, o++) words[o] = user[i] ? table[source[i]] : transparent;
    } else {
      for (; i < end; i++, o++) words[o] = table[source[i]];
    }
  }
}

function renderBytes(
  doc: MaskDocument, colours: RGBA[], source: Uint8Array, userOnly: boolean,
  rect: DirtyRect, out: Uint8ClampedArray,
): void {
  const w = doc.width;
  let o = 0;
  for (let y = rect.y; y < rect.y + rect.height; y++) {
    let i = y * w + rect.x;
    for (let x = 0; x < rect.width; x++, i++, o += 4) {
      const colour = userOnly && !doc.user[i] ? TRANSPARENT : (colours[source[i]] ?? TRANSPARENT);
      out[o] = colour[0];
      out[o + 1] = colour[1];
      out[o + 2] = colour[2];
      out[o + 3] = colour[3];
    }
  }
}

/** CSS colour string for an RGBA tuple whose alpha is 0..255. */
export function rgbaToCss(c: RGBA): string {
  return `rgba(${c[0]},${c[1]},${c[2]},${c[3] / 255})`;
}
