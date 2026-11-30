/**
 * Quick gamma preview on pixels already in the browser, while the server
 * renders the view again at the new gamma.
 *
 * Gamma g maps a stretched value v in [0, 1] to v ** (1 / g), so g above 1
 * lifts the shadows. An image rendered at gamma r already holds v ** (1 / r);
 * raising it to r / g gives v ** (1 / g).
 */

/** Lookup table from an 8-bit value to its value after `exponent`. */
export function gammaTable(exponent: number): Uint8ClampedArray {
  const table = new Uint8ClampedArray(256);
  for (let v = 0; v < 256; v++) table[v] = Math.round(255 * Math.pow(v / 255, exponent));
  return table;
}

/** Apply `exponent` to the red, green and blue of RGBA pixels, in place. */
export function applyGamma(pixels: Uint8ClampedArray, exponent: number): void {
  if (Math.abs(exponent - 1) < 1e-3) return;
  const table = gammaTable(exponent);
  for (let i = 0; i < pixels.length; i += 4) {
    pixels[i] = table[pixels[i]];
    pixels[i + 1] = table[pixels[i + 1]];
    pixels[i + 2] = table[pixels[i + 2]];
  }
}
