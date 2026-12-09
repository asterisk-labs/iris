/**
 * The segmentation page's store: one Zustand store assembled from slices.
 * Slices are spread flat, so state is read as `useSegmentationStore(s => s.showMask)`.
 *
 * Components read through narrow selectors. Actions that change several
 * slices at once (load, save, predict) are defined here.
 */

import { create } from 'zustand';
import { paintedPixels, usableClasses, MIN_CLASSES } from '../../segmentation/ai/sampling';
import { toConfusionMatrix } from '../../segmentation/ai/metrics';
import { loadMask, saveMask } from '../../services/masks';
import { MaskDocument, NO_LABEL } from '../../segmentation/mask/MaskDocument';
import { MaskHistory } from '../../segmentation/mask/history';
import { predictMask as requestPrediction, predictSeries as requestSeriesPrediction } from '../../services/prediction';
import type { PredictionResult } from '../../services/prediction';
import { AuthError, HttpError } from '../../services/http';
import { createConfigSlice } from './configSlice';
import { createMaskSlice } from './maskSlice';
import { createToolSlice } from './toolSlice';
import { createFilterSlice } from './filterSlice';
import { createNavigationSlice } from './navigationSlice';
import { createViewSlice } from './viewSlice';
import { createUiSlice } from './uiSlice';
import { createTimeSlice } from './timeSlice';
import type { MaskIoActions, SegmentationState, SliceCreator } from './types';

export * from './types';

/** The server's message, or only the status when it answered with an HTML error page */
const describeError = (error: unknown) => {
  if (!(error instanceof HttpError)) return String(error);
  return /^\s*</.test(error.body) ? `Server error (${error.status})` : error.body;
};

/** Undo steps kept per date of a time series; each is two full masks */
const SERIES_HISTORY_LENGTH = 15;

const createMaskIoActions: SliceCreator<MaskIoActions> = (set, get) => {
  /** Ids of the dates of the image's location, in date order, or null outside a time series */
  const siblingsOf = (imageId: string): string[] | null => {
    if (!get().config?.images?.timeseries) return null;
    const { images } = get();
    const location = images.find((i) => i.image_id === imageId)?.location;
    if (location === undefined) return null;
    return images
      .filter((i) => i.location === location)
      .sort((a, b) => ((a.date ?? '') < (b.date ?? '') ? -1 : 1))
      .map((i) => i.image_id);
  };

  /** Load the masks of every date of the location and show imageId. */
  const loadSeries = async (imageId: string, ids: string[], n: number) => {
    const dims = get().maskDimensions!;
    const classCount = Math.max(get().classes.length, 1);
    const loaded = await Promise.all(ids.map((id) => loadMask(id, n)));
    const docs: Record<string, MaskDocument> = {};
    const histories: Record<string, MaskHistory> = {};
    ids.forEach((id, k) => {
      const doc = new MaskDocument(dims.width, dims.height, classCount);
      const masks = loaded[k];
      if (masks) doc.replace(masks.final, masks.user);
      const history = new MaskHistory(SERIES_HISTORY_LENGTH);
      history.record(doc.snapshot());
      docs[id] = doc;
      histories[id] = history;
    });
    set({
      series: ids,
      seriesDates: ids.map((id) => get().images.find((i) => i.image_id === id)?.date ?? id),
      seriesDocs: docs,
      seriesHistories: histories,
      dirtyDates: [],
      timeIndex: -1,
      confusionMatrix: null,
    });
    get().goToDate(ids.indexOf(imageId));
    get().setMaskChanged(false);
    get().bumpSeries();
  };

  return {
  loadMaskForImage: async (imageId) => {
    if (get().isLoading) return;
    const dims = get().maskDimensions;
    if (!dims) {
      get().showErrorModal('Could not load mask: mask dimensions not available');
      return;
    }

    set({ isLoading: true });
    get().setLoadingMessage('Loading masks...');
    try {
      const n = dims.width * dims.height;
      const siblings = siblingsOf(imageId);
      if (siblings) {
        try {
          await loadSeries(imageId, siblings, n);
        } catch (error) {
          if (error instanceof AuthError) get().requestLogin();
          else get().showErrorModal(`Could not load the masks from the server!\n${describeError(error)}`);
        }
        return;
      }
      let masks: { final: Uint8Array; user: Uint8Array } | null;
      try {
        masks = await loadMask(imageId, n);
      } catch (error) {
        if (error instanceof AuthError) get().requestLogin();
        else get().showErrorModal(`Could not load the mask from the server!\n${describeError(error)}`);
        return;
      }
      get().setCurrentImage(imageId);
      get().setMasks(masks ? masks.final : new Uint8Array(n).fill(NO_LABEL), masks ? masks.user : new Uint8Array(n));
      get().maskHistory.clear();
      get().recordHistory();
      get().setMaskChanged(false);
    } finally {
      set({ isLoading: false });
      get().setLoadingMessage(null);
    }
  },

  saveCurrentMask: async () => {
    const { currentImageId, isLoading, maskDocument: doc, series, seriesDocs, maskChanged } = get();
    // Nothing to save until a mask has been loaded
    if (isLoading || !currentImageId || !doc) return;

    // In a time series every date with changes, or this one when none has
    const ids = series
      ? Array.from(new Set([...get().dirtyDates, ...(maskChanged || get().dirtyDates.length === 0 ? [currentImageId] : [])]))
      : [currentImageId];

    set({ isLoading: true });
    get().showNotice(ids.length > 1 ? `Saving ${ids.length} dates...` : 'Saving mask...');
    try {
      for (const id of ids) {
        const d = series ? seriesDocs[id] : doc;
        await saveMask(id, d.final, d.user);
        if (series) set({ dirtyDates: get().dirtyDates.filter((x) => x !== id) });
      }
      get().showNotice(ids.length > 1 ? `${ids.length} dates saved` : 'Mask saved', 1000);
      get().setMaskChanged(false);
      set({ maskSavedAt: Date.now() });
    } catch (error) {
      get().hideNotice();
      if (error instanceof AuthError) get().requestLogin();
      else get().showErrorModal(`Could not save the mask due to an internal problem!\n${describeError(error)}`);
      throw error;
    } finally {
      set({ isLoading: false });
    }
  },

  predictMask: async () => {
    if (get().series) return predictAllDates();
    const { isLoading, userPixelCounts, maskDocument: doc, currentImageId, config, classes } = get();
    if (isLoading) return;
    if (usableClasses(userPixelCounts).length < MIN_CLASSES) {
      throw new Error('You need to draw at least 10 pixels for more than one class to use the AI.');
    }
    if (!doc || !currentImageId || !config?.segmentation?.ai_model) return;

    set({ isLoading: true });
    get().setLoadingMessage('Train AI...');
    try {
      const { pixels, labels } = paintedPixels(doc.final, doc.user);
      let result;
      try {
        result = await requestPrediction(currentImageId, pixels, labels);
      } catch (error) {
        if (error instanceof AuthError) get().requestLogin();
        else if (error instanceof HttpError && error.status === 400) get().showErrorModal(error.body);
        else get().showErrorModal('Could not predict the mask due to a server problem!');
        return;
      }
      if (result.mask.length !== doc.length || result.errors.length !== doc.length) {
        get().showErrorModal('Could not predict the mask: the server returned the wrong number of pixels.');
        return;
      }

      get().setLoadingMessage('Process results...');
      doc.setErrors(result.errors);
      doc.applyPrediction(result.mask);
      set({
        maskRevision: doc.revision,
        predictionRevision: doc.revision,
        userPixelCounts: doc.counts(),
        confusionMatrix: toConfusionMatrix(result, classes.map(c => c.name)),
      });
      get().recordHistory();
      get().setMaskChanged(true);
    } finally {
      set({ isLoading: false });
      get().setLoadingMessage(null);
    }
  },
  };

  /**
   * One model from the pixels painted on all dates, predicting every date
   * on its own; painted pixels keep their class on every date.
   */
  async function predictAllDates() {
    const { isLoading, series, seriesDocs, seriesHistories, currentImageId, config, classes } = get();
    if (isLoading || !series || !currentImageId || !config?.segmentation?.ai_model) return;
    const painted: Record<string, { pixels: number[]; labels: number[] }> = {};
    const pooled: { [classId: number]: number; total: number } = { total: 0 };
    for (const id of series) {
      const doc = seriesDocs[id];
      const counts = doc.counts();
      if (!counts.total) continue;
      painted[id] = paintedPixels(doc.final, doc.user);
      for (const [c, n] of Object.entries(counts)) {
        if (c !== 'total') pooled[Number(c)] = (pooled[Number(c)] ?? 0) + n;
      }
      pooled.total += counts.total;
    }
    if (usableClasses(pooled).length < MIN_CLASSES) {
      throw new Error('You need to draw at least 10 pixels for more than one class, on any of the dates, to use the AI.');
    }

    set({ isLoading: true });
    get().setLoadingMessage(`Train AI on ${Object.keys(painted).length} of ${series.length} dates...`);
    try {
      let result;
      try {
        result = await requestSeriesPrediction(currentImageId, painted);
      } catch (error) {
        if (error instanceof AuthError) get().requestLogin();
        else if (error instanceof HttpError && error.status === 400) get().showErrorModal(error.body);
        else get().showErrorModal('Could not predict the masks due to a server problem!');
        return;
      }
      get().setLoadingMessage('Process results...');
      for (const id of series) {
        const doc = seriesDocs[id];
        const mask = result.masks[id];
        const errors = result.errors[id];
        if (!mask || !errors || mask.length !== doc.length) continue;
        doc.setErrors(errors);
        doc.applyPrediction(mask);
        seriesHistories[id].record(doc.snapshot());
        get().markDateDirty(id);
      }
      const doc = get().maskDocument!;
      const history = get().maskHistory;
      set({
        maskRevision: doc.revision,
        predictionRevision: doc.revision,
        userPixelCounts: doc.counts(),
        canUndo: history.canUndo(),
        canRedo: history.canRedo(),
        confusionMatrix: toConfusionMatrix(result as unknown as PredictionResult, classes.map(c => c.name)),
      });
      get().setMaskChanged(true);
      get().bumpSeries();
    } finally {
      set({ isLoading: false });
      get().setLoadingMessage(null);
    }
  }
};

export const useSegmentationStore = create<SegmentationState>()((...a) => ({
  ...createConfigSlice(...a),
  ...createMaskSlice(...a),
  ...createToolSlice(...a),
  ...createFilterSlice(...a),
  ...createNavigationSlice(...a),
  ...createViewSlice(...a),
  ...createUiSlice(...a),
  ...createTimeSlice(...a),
  ...createMaskIoActions(...a),
}));
