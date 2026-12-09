/**
 * The dates of a time series in the store, and a brush stroke swept across
 * them (painter.ts). Mouse events are replaced by the painter's functions,
 * which the map views call.
 */
import { describe, it, expect, beforeEach, vi } from 'vitest';
import { useSegmentationStore } from '../../stores/segmentationStore';
import { MaskDocument } from '../mask/MaskDocument';
import { MaskHistory } from '../mask/history';
import { continueStroke, endStroke, startStroke, stepTime } from './painter';
import { nearestFirst } from './viewCache';

const initial = useSegmentationStore.getState();
const store = () => useSegmentationStore.getState();
const SIZE = 10;
const ids = ['p@2020-01-01', 'p@2020-02-01', 'p@2020-03-01', 'p@2020-04-01', 'p@2020-05-01'];

/** A location of five dates with empty masks, showing the first */
function openSeries() {
  const docs = Object.fromEntries(ids.map((id) => [id, new MaskDocument(SIZE, SIZE, 3)]));
  const histories = Object.fromEntries(ids.map((id) => {
    const h = new MaskHistory();
    h.record(docs[id].snapshot());
    return [id, h];
  }));
  useSegmentationStore.setState({
    series: ids, seriesDates: ids.map((id) => id.split('@')[1]), seriesDocs: docs, seriesHistories: histories,
    dirtyDates: [], timeIndex: -1, currentTool: 'draw', toolSize: 1, currentClass: 2,
    imageDimensions: { width: SIZE, height: SIZE }, maskDimensions: { width: SIZE, height: SIZE },
    maskArea: [0, 0, SIZE, SIZE], images: ids.map((id) => ({
      image_id: id, has_user_annotation: false, has_any_annotation: false, annotation_count: 0,
      location: 'p', date: id.split('@')[1],
    })),
  });
  store().goToDate(0);
}

const painted = (k: number) => store().seriesDocs[ids[k]].counts().total;

beforeEach(() => {
  useSegmentationStore.setState({ ...initial, maskHistory: new MaskHistory() }, true);
  vi.spyOn(window.history, 'replaceState').mockImplementation(() => {});
  openSeries();
});

describe('dates of a time series', () => {
  it('shows each date with its own mask and remembers which have changes', () => {
    startStroke([1, 1]);
    endStroke();
    expect(painted(0)).toBe(1);
    stepTime(1);
    expect(store().currentImageId).toBe(ids[1]);
    expect(store().maskDocument).toBe(store().seriesDocs[ids[1]]);
    expect(store().maskChanged).toBe(false);
    expect(store().dirtyDates).toEqual([ids[0]]);
    stepTime(-5);
    expect(store().timeIndex).toBe(0);
    expect(store().maskChanged).toBe(true);
  });

  it('paints a stroke on every date from where it started to where it ended', () => {
    store().goToDate(1);
    startStroke([1, 1]);
    stepTime(1);
    stepTime(1);
    expect(store().sweep).toEqual({ from: 1, to: 3 });
    // Painted after leaving date 1, but date 1 gets it too
    continueStroke([1, 5]);
    endStroke();
    expect(store().sweep).toBe(null);
    expect([0, 1, 2, 3, 4].map(painted)).toEqual([0, 5, 5, 5, 0]);
    expect(store().seriesDocs[ids[2]].final[5 * SIZE + 1]).toBe(2);
    expect(store().dirtyDates.sort()).toEqual([ids[1], ids[2], ids[3]]);
  });

  it('puts back a date the stroke passed and then came back from', () => {
    startStroke([2, 2]);
    stepTime(1);
    stepTime(1);
    stepTime(-1);
    endStroke();
    expect([0, 1, 2, 3, 4].map(painted)).toEqual([1, 1, 0, 0, 0]);
  });

  it('retracts from a date as soon as the sweep steps back off it', () => {
    store().goToDate(1);
    startStroke([2, 2]);
    stepTime(2);
    expect([0, 1, 2, 3, 4].map(painted)).toEqual([0, 1, 1, 1, 0]);
    stepTime(-1);
    // Still holding the button: date 3 is already back as it was
    expect([0, 1, 2, 3, 4].map(painted)).toEqual([0, 1, 1, 0, 0]);
    expect(store().dirtyDates).not.toContain(ids[3]);
    expect(store().sweep).toEqual({ from: 1, to: 2 });
    // Back past the start, the other way
    stepTime(-2);
    expect([0, 1, 2, 3, 4].map(painted)).toEqual([1, 1, 0, 0, 0]);
    expect(store().sweep).toEqual({ from: 1, to: 0 });
    endStroke();
    expect([0, 1, 2, 3, 4].map(painted)).toEqual([1, 1, 0, 0, 0]);
    expect(store().dirtyDates.sort()).toEqual([ids[0], ids[1]]);
  });

  it('keeps unsaved changes a retracted date already had', () => {
    store().goToDate(1);
    startStroke([5, 5]);
    endStroke();
    store().goToDate(0);
    startStroke([2, 2]);
    stepTime(1);
    stepTime(-1);
    endStroke();
    expect(painted(1)).toBe(1);
    expect(store().dirtyDates).toContain(ids[1]);
  });

  it('erases across dates as well', () => {
    for (const id of ids) store().seriesDocs[id].paint([0, 1, 2], 1);
    store().setCurrentTool('eraser');
    store().setToolSize(1);
    startStroke([1, 0]);
    stepTime(2);
    endStroke();
    expect([0, 1, 2, 3, 4].map(painted)).toEqual([2, 2, 2, 3, 3]);
  });

  it('makes each date of a sweep one undo step', () => {
    startStroke([1, 1]);
    stepTime(1);
    endStroke();
    store().goToDate(0);
    store().undo();
    expect(painted(0)).toBe(0);
    expect(painted(1)).toBe(1);
  });
});

describe('nearestFirst', () => {
  it('orders around the index', () => {
    expect(nearestFirst([0, 1, 2, 3, 4, 5], 2)).toEqual([2, 3, 1, 4, 0, 5]);
    expect(nearestFirst([0, 1, 2], 0)).toEqual([0, 1, 2]);
    expect(nearestFirst([0, 1, 2], 2)).toEqual([2, 1, 0]);
  });
});
