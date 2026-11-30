import type { FilterSlice, SliceCreator, SegmentationState, ViewStretch } from './types';
import { getAutoStretch } from '../../services/stretch';

const clamp = (value: number) => Math.max(0, Math.min(800, value));
/** Brightness in percent; 100 is the view as configured */
export const BRIGHTNESS_MAX = 800;
/** Gamma above 1 lifts the shadows; see src/segmentation/map/gamma.ts */
export const GAMMA_MIN = 0.2;
export const GAMMA_MAX = 5;
export const DEFAULT_STRETCH: ViewStretch = { brightness: 100, gamma: 1, auto: false };

const clampBrightness = (value: number) => Math.max(0, Math.min(BRIGHTNESS_MAX, Math.round(value)));
const clampGamma = (value: number) => Math.max(GAMMA_MIN, Math.min(GAMMA_MAX, Math.round(value * 100) / 100));

/**
 * Each image is a new page load, so the stretches are kept in localStorage
 * (one per server, since each runs on its own origin) to carry auto and the
 * slider values on to the next image.
 */
const STORAGE_KEY = 'iris.viewStretches';

const loadStretches = (): Record<string, ViewStretch> => {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? '{}');
    return saved && typeof saved === 'object' ? saved : {};
  } catch {
    return {};
  }
};

const saveStretches = (stretches: Record<string, ViewStretch>) => {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(stretches));
  } catch {
    // Private windows and full storage: the stretch then lasts one image
  }
};

/** The brightness and gamma of a view (by name), or the defaults */
export const stretchOf = (state: Pick<SegmentationState, 'stretches'>, view: string): ViewStretch =>
  state.stretches[view] ?? DEFAULT_STRETCH;

export const createFilterSlice: SliceCreator<FilterSlice> = (set, get) => ({
  stretches: loadStretches(),
  saturation: 100,
  contrast: false,
  invert: false,

  setStretch: (view, change) => {
    set((s) => {
      const old = stretchOf(s, view);
      return {
        stretches: {
          ...s.stretches,
          [view]: {
            brightness: clampBrightness(change.brightness ?? old.brightness),
            gamma: clampGamma(change.gamma ?? old.gamma),
            // Moving a slider by hand turns auto off
            auto: change.auto ?? false,
          },
        },
      };
    });
    saveStretches(get().stretches);
  },
  autoStretch: async (view, imageId) => {
    try {
      const values = await getAutoStretch(imageId, view);
      get().setStretch(view, { ...values, auto: true });
    } catch (error) {
      console.warn(`No automatic stretch for view '${view}':`, error);
    }
  },
  setSaturation: (value) => set({ saturation: clamp(value) }),
  setContrast: (enabled) => set({ contrast: enabled }),
  setInvert: (enabled) => set({ invert: enabled }),
  // The keys and side-panel buttons step every view shown at once
  changeBrightness: (up) => {
    set((s) => {
      const names = new Set([...Object.keys(s.stretches), ...s.getCurrentViews().map((v) => v.name)]);
      const stretches = { ...s.stretches };
      names.forEach((name) => {
        const old = stretchOf(s, name);
        stretches[name] = { ...old, brightness: clampBrightness(old.brightness + (up ? 10 : -10)), auto: false };
    });
    return { stretches };
    });
    saveStretches(get().stretches);
  },
  changeSaturation: (up) => get().setSaturation(get().saturation + (up ? 20 : -20)),
  resetFilters: () => {
    set({ stretches: {}, saturation: 100, contrast: false, invert: false });
    saveStretches({});
  },
});
