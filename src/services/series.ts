/**
 * Band values of one pixel on every date of a location
 * (GET /images/<id>/series?x=&y=).
 */

import { appUrls, ensureOk } from './http';

export interface PixelSeries {
  ids: string[];
  dates: string[];
  /** Per source: one list of band values per date, or one list shared by all dates */
  sources: Record<string, { per_date: true; values: number[][] } | { per_date: false; values: number[] }>;
}

export async function fetchPixelSeries(imageId: string, x: number, y: number, signal?: AbortSignal): Promise<PixelSeries> {
  const response = await ensureOk(await fetch(
    `${appUrls().main}api/v1/images/${encodeURIComponent(imageId)}/series?x=${x}&y=${y}`,
    { credentials: 'same-origin', signal },
  ));
  return response.json();
}
