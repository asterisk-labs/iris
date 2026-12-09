/**
 * Painting with the brush
 *
 * The map views pass the image pixel under the mouse; a stroke stamps the
 * brush along the way from one pixel to the next, so fast strokes have no
 * gaps, and makes one undo step.
 *
 * In a time series a stroke can sweep through the dates: stepping to
 * another date while the button is held (stepTime) carries the stroke so
 * far onto it, and on release the whole stroke is painted on every date
 * from the one it started on to the one on screen, inclusive. Stepping back
 * towards the start retracts the sweep: the date left behind is put back as
 * it was straight away, so overshooting by a date or two costs nothing.
 */

import { useSegmentationStore } from '../../stores/segmentationStore';
import type { MaskSnapshot } from '../mask/MaskDocument';
import { brushPixels, strokePoints } from '../geometry/brush';

type Pixel = [number, number];

let last: Pixel | null = null;
let active = false;
let changed = false;
/** Every pixel of the stroke so far, on whichever date it was painted */
let strokePixels = new Set<number>();
/** Date the stroke started on, and how each date it reached looked before */
let sweepFrom = -1;
let before = new Map<string, MaskSnapshot>();
/** Dates that had unsaved changes before the stroke reached them */
let wasDirty = new Set<string>();

const store = () => useSegmentationStore.getState();
const strokeClass = () => (store().currentTool === 'eraser' ? null : store().currentClass);

function stamp(pixel: Pixel) {
  const s = store();
  const image = s.imageDimensions;
  if (!s.maskDocument || !image || !s.maskArea || !s.maskDimensions) return;
  const visible = { x0: 0, y0: 0, x1: image.width, y1: image.height };
  const pixels = new Set<number>();
  for (const cursor of last ? strokePoints(last, pixel) : [pixel]) {
    for (const i of brushPixels({
      shape: 'square', size: s.toolSize, cursor, maskArea: s.maskArea, maskSize: s.maskDimensions, visible,
    })) pixels.add(i);
  }
  last = pixel;
  if (pixels.size === 0) return;
  pixels.forEach((i) => strokePixels.add(i));
  s.paintPixels(Array.from(pixels), strokeClass());
  changed = true;
}

export function startStroke(pixel: Pixel): void {
  const s = store();
  if (s.currentTool === 'move') return;
  active = true;
  last = null;
  changed = false;
  strokePixels = new Set();
  before = new Map();
  wasDirty = new Set(s.dirtyDates);
  sweepFrom = s.series ? s.timeIndex : -1;
  if (s.series && s.maskDocument && s.currentImageId) before.set(s.currentImageId, s.maskDocument.snapshot());
  stamp(pixel);
}

export function continueStroke(pixel: Pixel): void {
  if (active) stamp(pixel);
}

export function strokeActive(): boolean {
  return active;
}

/** Put a date the sweep has retracted from back as it was before the stroke */
function retract(id: string): void {
  const s = store();
  const old = before.get(id);
  const doc = s.seriesDocs[id];
  if (!old || !doc) return;
  doc.replace(old.final, old.user);
  before.delete(id);
  if (!wasDirty.has(id)) {
    useSegmentationStore.setState({ dirtyDates: s.dirtyDates.filter((x) => x !== id) });
  }
  s.bumpSeries();
}

/**
 * Go `delta` dates on, one at a time; during a stroke, carry it onto each
 * date reached, retract it from a date left on the way back towards the
 * start, and show the range it now covers.
 */
export function stepTime(delta: number): void {
  const s = store();
  if (!s.series) return;
  const step = Math.sign(delta);
  for (let n = 0; n < Math.abs(delta); n++) {
    const target = store().timeIndex + step;
    if (target < 0 || target >= s.series.length) break;
    const left = store().currentImageId;
    const leftIndex = store().timeIndex;
    store().goToDate(target);
    if (!active) continue;
    const backwards = Math.abs(target - sweepFrom) < Math.abs(leftIndex - sweepFrom);
    if (backwards && left) retract(left);
    const { maskDocument: doc, currentImageId } = store();
    if (!doc || !currentImageId) continue;
    if (!before.has(currentImageId)) before.set(currentImageId, doc.snapshot());
    if (strokePixels.size) {
      store().paintPixels(Array.from(strokePixels), strokeClass());
      changed = true;
    }
    store().setSweep({ from: sweepFrom, to: target });
  }
}

export function endStroke(): void {
  if (!active) return;
  active = false;
  last = null;
  const s = store();
  const sweeping = s.series !== null && sweepFrom >= 0 && sweepFrom !== s.timeIndex;
  if (sweeping && s.series) {
    const lo = Math.min(sweepFrom, s.timeIndex);
    const hi = Math.max(sweepFrom, s.timeIndex);
    const pixels = Array.from(strokePixels);
    const classId = strokeClass();
    s.series.forEach((id, k) => {
      if (k === s.timeIndex) return;
      const doc = s.seriesDocs[id];
      const history = s.seriesHistories[id];
      if (k >= lo && k <= hi) {
        // The whole stroke, also what was painted after leaving this date
        if (classId === null) doc.erase(pixels);
        else doc.paint(pixels, classId);
        history.discardFuture();
        history.record(doc.snapshot());
        s.markDateDirty(id);
      } else {
        const old = before.get(id);
        if (old) doc.replace(old.final, old.user);
      }
    });
    s.bumpSeries();
  }
  if (changed) store().recordHistory();
  store().setSweep(null);
  changed = false;
  strokePixels = new Set();
  before = new Map();
  sweepFrom = -1;
}
