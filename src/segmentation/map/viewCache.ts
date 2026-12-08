/**
 * Rendered views, fetched once and kept decoded
 *
 * A view of an image is a PNG the server renders. Stepping through the
 * dates of a time series has to show the next one at once, so the views
 * are fetched ahead, decoded off the main thread into ImageBitmaps, and
 * kept (least recently used dropped first) for drawing straight onto the
 * canvas of the map.
 *
 * At most FETCHES requests run at a time. Requests wait in a queue that
 * `prefetch` reorders, so the dates next to the one on screen come first.
 */

import { appUrls } from '../../services/http';

/** Decoded views kept; a 1024 x 1024 view takes 4 MB */
const MAX_ENTRIES = 240;
const FETCHES = 6;

type Key = string;
const keyOf = (imageId: string, view: string): Key => `${view}\u0000${imageId}`;

const ready = new Map<Key, ImageBitmap>();
const pending = new Map<Key, Promise<ImageBitmap>>();
const resolvers = new Map<Key, { resolve: (b: ImageBitmap) => void; reject: (e: unknown) => void }>();
let queue: { imageId: string; view: string }[] = [];
/** Keys being fetched now */
const inflight = new Set<Key>();
const listeners = new Set<() => void>();

function touch(key: Key, bitmap: ImageBitmap) {
  ready.delete(key);
  ready.set(key, bitmap);
  while (ready.size > MAX_ENTRIES) {
    const [oldest, old] = ready.entries().next().value as [Key, ImageBitmap];
    ready.delete(oldest);
    old.close();
  }
}

async function load(imageId: string, view: string): Promise<ImageBitmap> {
  const url = `${appUrls().main}api/v1/images/${encodeURIComponent(imageId)}/views/${encodeURIComponent(view)}`;
  const response = await fetch(url, { credentials: 'same-origin' });
  if (!response.ok) throw new Error(`View ${view} of ${imageId}: ${response.status}`);
  return createImageBitmap(await response.blob());
}

function pump() {
  while (inflight.size < FETCHES && queue.length > 0) {
    const { imageId, view } = queue.shift()!;
    const key = keyOf(imageId, view);
    const handlers = resolvers.get(key);
    if (!handlers || inflight.has(key)) continue;
    inflight.add(key);
    load(imageId, view)
      .then((bitmap) => {
        touch(key, bitmap);
        handlers.resolve(bitmap);
        listeners.forEach((l) => l());
      })
      .catch((error) => handlers.reject(error))
      .finally(() => {
        resolvers.delete(key);
        pending.delete(key);
        inflight.delete(key);
        pump();
      });
  }
}

const queued = (imageId: string, view: string) =>
  queue.findIndex((q) => q.imageId === imageId && q.view === view);

/** The promise of a view that is not cached yet, made and queued if needed */
function ensurePending(imageId: string, view: string): Promise<ImageBitmap> {
  const key = keyOf(imageId, view);
  let promise = pending.get(key);
  if (!promise) {
    promise = new Promise<ImageBitmap>((resolve, reject) => resolvers.set(key, { resolve, reject }));
    pending.set(key, promise);
    queue.push({ imageId, view });
  }
  return promise;
}

function request(imageId: string, view: string, urgent: boolean): Promise<ImageBitmap> {
  const key = keyOf(imageId, view);
  const done = ready.get(key);
  if (done) {
    touch(key, done);
    return Promise.resolve(done);
  }
  const promise = ensurePending(imageId, view);
  if (urgent) {
    // To the front of the queue, if it has not started
    const at = queued(imageId, view);
    if (at > 0) queue.unshift(...queue.splice(at, 1));
  }
  pump();
  return promise;
}

/** The decoded view, at once when it is cached. */
export function cachedView(imageId: string, view: string): ImageBitmap | null {
  return ready.get(keyOf(imageId, view)) ?? null;
}

/** The decoded view, fetched first in line if it is not cached. */
export function getView(imageId: string, view: string): Promise<ImageBitmap> {
  return request(imageId, view, true);
}

/**
 * Fetch the views of these images in the background, in the order given
 * (nearest first), ahead of anything an earlier call queued.
 */
export function prefetch(imageIds: string[], views: string[]): void {
  const wanted: { imageId: string; view: string }[] = [];
  for (const imageId of imageIds) {
    for (const view of views) {
      if (ready.has(keyOf(imageId, view))) continue;
      const at = queued(imageId, view);
      if (at >= 0) queue.splice(at, 1);
      wanted.push({ imageId, view });
    }
  }
  const rest = queue;
  queue = [];
  for (const w of wanted) {
    const key = keyOf(w.imageId, w.view);
    if (inflight.has(key)) continue;
    if (pending.has(key)) queue.push(w);
    else ensurePending(w.imageId, w.view).catch(() => {});
  }
  queue.push(...rest);
  pump();
}

/** Whether every view of the image is cached */
export function isCached(imageId: string, views: string[]): boolean {
  return views.every((view) => ready.has(keyOf(imageId, view)));
}

/** Run `listener` whenever a view has been fetched; returns a function to stop. */
export function onViewCached(listener: () => void): () => void {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}

/** Order the dates around the one on screen: index, +1, -1, +2, -2... */
export function nearestFirst<T>(items: T[], index: number): T[] {
  const out: T[] = [];
  for (let d = 0; out.length < items.length; d++) {
    if (index + d < items.length && index + d >= 0) out.push(items[index + d]);
    if (d > 0 && index - d >= 0 && index - d < items.length) out.push(items[index - d]);
    if (index + d >= items.length && index - d < 0) break;
  }
  return out;
}
