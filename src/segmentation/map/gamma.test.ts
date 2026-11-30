import { describe, it, expect } from 'vitest';
import { applyGamma, gammaTable } from './gamma';

describe('gamma preview', () => {
  it('keeps black and white, and lifts the middle for exponents below 1', () => {
    const table = gammaTable(0.5);
    expect(table[0]).toBe(0);
    expect(table[255]).toBe(255);
    expect(table[64]).toBe(Math.round(255 * Math.sqrt(64 / 255)));
  });

  it('changes red, green and blue but not alpha', () => {
    const pixels = new Uint8ClampedArray([64, 128, 192, 100]);
    applyGamma(pixels, 0.5);
    expect(Array.from(pixels)).toEqual([128, 181, 221, 100]);
  });

  it('leaves pixels alone at exponent 1', () => {
    const pixels = new Uint8ClampedArray([1, 2, 3, 4]);
    applyGamma(pixels, 1);
    expect(Array.from(pixels)).toEqual([1, 2, 3, 4]);
  });
});
