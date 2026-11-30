/** Asking the server for a brightness and gamma that suit a view of an image. */

import { appUrls, ensureOk } from './http';

/** Brightness in percent and gamma, as the per-view sliders hold them */
export async function getAutoStretch(imageId: string, view: string): Promise<{ brightness: number; gamma: number }> {
  const response = await ensureOk(await fetch(
    `${appUrls().main}api/v1/images/${encodeURIComponent(imageId)}/views/${encodeURIComponent(view)}/auto`,
    { credentials: 'same-origin' },
  ));
  const { brightness, gamma } = await response.json();
  return { brightness: Math.round(brightness * 100), gamma };
}
