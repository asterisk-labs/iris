import type { FilterSlice, SliceCreator } from './types';

const clamp = (value: number) => Math.max(0, Math.min(800, value));
/** Gamma above 1 lifts the shadows; see src/segmentation/map/gamma.ts */
export const GAMMA_MIN = 0.2;
export const GAMMA_MAX = 5;

export const createFilterSlice: SliceCreator<FilterSlice> = (set, get) => ({
  brightness: 100,
  gamma: 1,
  saturation: 100,
  contrast: false,
  invert: false,

  setBrightness: (value) => set({ brightness: clamp(value) }),
  setGamma: (value) => set({ gamma: Math.max(GAMMA_MIN, Math.min(GAMMA_MAX, Math.round(value * 100) / 100)) }),
  setSaturation: (value) => set({ saturation: clamp(value) }),
  setContrast: (enabled) => set({ contrast: enabled }),
  setInvert: (enabled) => set({ invert: enabled }),
  changeBrightness: (up) => get().setBrightness(get().brightness + (up ? 10 : -10)),
  changeSaturation: (up) => get().setSaturation(get().saturation + (up ? 20 : -20)),
  resetFilters: () => set({ brightness: 100, gamma: 1, saturation: 100, contrast: false, invert: false }),
});
