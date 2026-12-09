/**
 * The dates of one location in a time series.
 *
 * Every date has its own MaskDocument and MaskHistory, all loaded when the
 * location is opened (see loadMaskForImage in index.ts). Going to another
 * date only swaps which document the mask slice shows and edits, so it is
 * instant; the canvas of the mask redraws from the new document.
 */

import { imageUrl } from '../../services/http';
import type { SliceCreator, TimeSlice } from './types';

export const createTimeSlice: SliceCreator<TimeSlice> = (set, get) => ({
  series: null,
  seriesDates: [],
  timeIndex: 0,
  seriesDocs: {},
  seriesHistories: {},
  dirtyDates: [],
  sweep: null,
  seriesRevision: 0,
  seriesInfoOpen: false,
  pinnedPixel: null,

  goToDate: (index) => {
    const { series, timeIndex, seriesDocs, seriesHistories, currentImageId, maskChanged } = get();
    if (!series || series.length === 0) return;
    const k = Math.max(0, Math.min(series.length - 1, index));
    if (k === timeIndex && series[k] === currentImageId) return;
    if (maskChanged && currentImageId) get().markDateDirty(currentImageId);

    const id = series[k];
    const doc = seriesDocs[id];
    const history = seriesHistories[id];
    if (!doc || !history) return;
    set({
      timeIndex: k,
      maskDocument: doc,
      maskHistory: history,
      maskRevision: doc.revision,
      userPixelCounts: doc.counts(),
      canUndo: history.canUndo(),
      canRedo: history.canRedo(),
      predictionRevision: null,
    });
    get().setCurrentImage(id);
    // maskChanged is per date: whether this one has unsaved changes
    set({ maskChanged: get().dirtyDates.includes(id) });
    // A reload opens the date on screen
    window.history.replaceState(window.history.state, '', imageUrl(id));
  },

  stepDate: (delta) => get().goToDate(get().timeIndex + delta),

  markDateDirty: (imageId) => {
    const { dirtyDates, series } = get();
    if (!series || dirtyDates.includes(imageId)) return;
    set({ dirtyDates: [...dirtyDates, imageId] });
  },

  bumpSeries: () => set({ seriesRevision: get().seriesRevision + 1 }),

  setSweep: (sweep) => set({ sweep }),

  toggleSeriesInfo: () => set({ seriesInfoOpen: !get().seriesInfoOpen }),

  setPinnedPixel: (pinnedPixel) => set({ pinnedPixel }),
});
