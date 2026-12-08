/**
 * The values of one pixel on every date of a time series, in a panel
 * that floats over the views and can be dragged by its title.
 *
 * It follows the pixel under the mouse and keeps the last one when the
 * mouse leaves the views; Pin holds it. It shows:
 *
 * - reflectance of a few bands and two indices (NDVI, and NDSI for snow)
 *   over time, when the per-date source looks like Sentinel-2 (12 or 13
 *   bands in the usual order); other sources show their first bands;
 * - the class on each date at that pixel, from the masks in the browser:
 *   solid where painted, faded where the AI filled it in;
 * - any source shared by all dates (an annual embedding) as a row of cells.
 *
 * Clicking a date in the chart goes to it.
 */

import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useShallow } from 'zustand/react/shallow';
import { useTheme } from '../../contexts/ThemeContext';
import { useSegmentationStore } from '../../stores/segmentationStore';
import { fetchPixelSeries, PixelSeries } from '../../services/series';
import { NO_LABEL } from '../../segmentation/mask/MaskDocument';

const WIDTH = 440;
const PLOT = { left: 36, right: 10, top: 8, height: 96 };

/** Band index (0-based) of Sentinel-2 bands in a 13-band L1C or 12-band L2A stack */
const s2Bands = (count: number): Record<string, number> | null => {
  if (count === 13) return { B2: 1, B3: 2, B4: 3, B8: 7, B11: 11, B12: 12 };
  if (count === 12) return { B2: 1, B3: 2, B4: 3, B8: 7, B11: 10, B12: 11 };
  return null;
};

const BAND_COLOURS: Record<string, string> = {
  B2: '#3a6fd8', B3: '#2f9e44', B4: '#d63b3b', B8: '#8c2d8c', B11: '#b5832a', B12: '#6b4a1f',
};
const GENERIC_COLOURS = ['#3a6fd8', '#2f9e44', '#d63b3b', '#8c2d8c', '#b5832a', '#6b4a1f'];

const dayOf = (date: string) => {
  const t = Date.parse(date);
  return Number.isNaN(t) ? null : t / 86400000;
};

/** Blue for negative, red for positive, white at zero */
const diverging = (v: number, scale: number) => {
  const t = Math.max(-1, Math.min(1, v / scale));
  const a = Math.round(255 * (1 - Math.abs(t)));
  return t < 0 ? `rgb(${a}, ${a}, 255)` : `rgb(255, ${a}, ${a})`;
};

const SeriesInfoPanel: React.FC = () => {
  const { theme } = useTheme();
  const { open, series, seriesDates, timeIndex, cursor, pinned, maskArea, maskDimensions, classes } =
    useSegmentationStore(useShallow((s) => ({
      open: s.seriesInfoOpen, series: s.series, seriesDates: s.seriesDates, timeIndex: s.timeIndex,
      cursor: s.cursor, pinned: s.pinnedPixel, maskArea: s.maskArea, maskDimensions: s.maskDimensions,
      classes: s.classes,
    })));
  useSegmentationStore((s) => s.seriesRevision);
  useSegmentationStore((s) => s.maskRevision);

  // The pixel shown: pinned, under the mouse, or the last one under the mouse
  const [last, setLast] = useState<[number, number] | null>(null);
  useEffect(() => { if (cursor) setLast(cursor); }, [cursor]);
  const pixel = pinned ?? cursor ?? last;

  const [data, setData] = useState<PixelSeries | null>(null);
  const [error, setError] = useState<string | null>(null);
  const cache = useRef(new Map<string, PixelSeries>());
  const location = series?.[0];

  useEffect(() => {
    if (!open || !pixel || !location) return undefined;
    const key = `${location}:${pixel[0]},${pixel[1]}`;
    const hit = cache.current.get(key);
    if (hit) {
      setData(hit);
      return undefined;
    }
    const controller = new AbortController();
    // Wait for the mouse to settle a little
    const timer = window.setTimeout(() => {
      fetchPixelSeries(location, pixel[0], pixel[1], controller.signal)
        .then((result) => {
          if (cache.current.size > 500) cache.current.clear();
          cache.current.set(key, result);
          setData(result);
          setError(null);
        })
        .catch((e) => { if (!controller.signal.aborted) setError(String(e)); });
    }, 60);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [open, pixel?.[0], pixel?.[1], location]); // eslint-disable-line react-hooks/exhaustive-deps

  const [position, setPosition] = useState<{ x: number; y: number } | null>(null);
  const dragging = useRef<{ dx: number; dy: number } | null>(null);
  useEffect(() => {
    const move = (e: MouseEvent) => {
      if (dragging.current) setPosition({ x: e.clientX - dragging.current.dx, y: e.clientY - dragging.current.dy });
    };
    const up = () => { dragging.current = null; };
    window.addEventListener('mousemove', move);
    window.addEventListener('mouseup', up);
    return () => {
      window.removeEventListener('mousemove', move);
      window.removeEventListener('mouseup', up);
    };
  }, []);

  const perDate = useMemo(() => {
    if (!data) return null;
    const entry = Object.entries(data.sources).find(([, s]) => s.per_date);
    return entry ? { name: entry[0], values: entry[1].values as number[][] } : null;
  }, [data]);
  const shared = useMemo(
    () => (data ? Object.entries(data.sources).filter(([, s]) => !s.per_date)
      .map(([name, s]) => ({ name, values: s.values as number[] })) : []),
    [data],
  );

  if (!open || !series) return null;

  // x position of each date, by days between them when the ids are dates
  const plotWidth = WIDTH - 24 - PLOT.left - PLOT.right;
  const days = seriesDates.map(dayOf);
  const dated = days.every((d) => d !== null);
  const d0 = dated ? (days[0] as number) : 0;
  const span = dated ? Math.max(1, (days[days.length - 1] as number) - d0) : Math.max(1, series.length - 1);
  const xOf = (k: number) => PLOT.left + plotWidth * ((dated ? (days[k] as number) - d0 : k) / span);

  // Lines of the chart
  const bandCount = perDate?.values[0]?.length ?? 0;
  const s2 = s2Bands(bandCount);
  const lines: { name: string; colour: string; values: (number | null)[] }[] = [];
  const indices: { name: string; colour: string; values: (number | null)[] }[] = [];
  if (perDate) {
    if (s2) {
      for (const band of ['B2', 'B3', 'B4', 'B8', 'B11']) {
        lines.push({ name: band, colour: BAND_COLOURS[band], values: perDate.values.map((v) => v[s2[band]] / 10000) });
      }
      const ratio = (a: string, b: string) => perDate.values.map((v) => {
        const sum = v[s2[a]] + v[s2[b]];
        return sum > 0 ? (v[s2[a]] - v[s2[b]]) / sum : null;
      });
      indices.push({ name: 'NDVI', colour: '#2f9e44', values: ratio('B8', 'B4') });
      indices.push({ name: 'NDSI', colour: '#1aa3c4', values: ratio('B3', 'B11') });
    } else {
      for (let b = 0; b < Math.min(bandCount, 6); b++) {
        lines.push({ name: `B${b + 1}`, colour: GENERIC_COLOURS[b], values: perDate.values.map((v) => v[b]) });
      }
    }
  }
  const lineMax = Math.max(1e-6, ...lines.flatMap((l) => l.values.filter((v): v is number => v !== null)));
  const yTop = (v: number) => PLOT.top + PLOT.height * (1 - v / (s2 ? Math.min(Math.max(lineMax, 0.3), 1.2) : lineMax));
  const yIndex = (v: number) => PLOT.top + PLOT.height * (1 - (v + 1) / 2);
  const path = (values: (number | null)[], y: (v: number) => number) =>
    values.map((v, k) => (v === null ? '' : `${k === 0 || values[k - 1] === null ? 'M' : 'L'}${xOf(k).toFixed(1)},${y(Math.max(-1, v)).toFixed(1)}`)).join(' ');

  // Class at the pixel on each date
  const doc = (id: string) => useSegmentationStore.getState().seriesDocs[id];
  const maskIndex = pixel && maskArea && maskDimensions
    && pixel[0] >= maskArea[0] && pixel[0] < maskArea[2] && pixel[1] >= maskArea[1] && pixel[1] < maskArea[3]
    ? (pixel[1] - maskArea[1]) * maskDimensions.width + (pixel[0] - maskArea[0]) : null;
  const labels = series.map((id) => {
    const d = doc(id);
    if (!d || maskIndex === null) return null;
    const c = d.final[maskIndex];
    return c === NO_LABEL || c >= classes.length ? null : { c, user: d.user[maskIndex] === 1 };
  });

  const chartHeight = PLOT.top + PLOT.height + 4;
  const pickDate = (e: React.MouseEvent<SVGSVGElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    const x = e.clientX - box.left;
    let best = 0;
    series.forEach((_, k) => { if (Math.abs(xOf(k) - x) < Math.abs(xOf(best) - x)) best = k; });
    useSegmentationStore.getState().goToDate(best);
  };
  const currentLine = (
    <line x1={xOf(timeIndex)} x2={xOf(timeIndex)} y1={PLOT.top - 4} y2={PLOT.top + PLOT.height}
      stroke={theme.primary} strokeWidth={1.5} strokeDasharray="3 2" />
  );
  const axis = (ticks: [number, string][], y: (v: number) => number) => (
    <g fontSize={9} fill={theme.gray500}>
      {ticks.map(([v, label]) => (
        <g key={label}>
          <line x1={PLOT.left} x2={PLOT.left + plotWidth} y1={y(v)} y2={y(v)} stroke={theme.gray200} strokeWidth={0.5} />
          <text x={PLOT.left - 4} y={y(v) + 3} textAnchor="end">{label}</text>
        </g>
      ))}
    </g>
  );
  const top = s2 ? Math.min(Math.max(lineMax, 0.3), 1.2) : lineMax;

  const panelStyle: React.CSSProperties = {
    position: 'fixed',
    ...(position ? { left: position.x, top: position.y } : { right: 360, top: 66 }),
    width: WIDTH, zIndex: 1100, background: theme.panelBg, color: theme.gray800,
    border: `1px solid ${theme.panelBorder}`, borderRadius: 8, boxShadow: '0 6px 24px rgba(0,0,0,0.25)',
    fontSize: 12, userSelect: 'none',
  };

  return (
    <div className="series-info-panel" style={panelStyle}>
      <div
        onMouseDown={(e) => {
          const box = e.currentTarget.parentElement!.getBoundingClientRect();
          dragging.current = { dx: e.clientX - box.left, dy: e.clientY - box.top };
        }}
        style={{
          display: 'flex', alignItems: 'center', gap: 8, padding: '6px 10px', cursor: 'move',
          background: theme.panelHeaderBg, borderBottom: `1px solid ${theme.panelBorder}`,
          borderRadius: '8px 8px 0 0',
        }}
      >
        <b style={{ flex: 1 }}>
          {pixel ? `Pixel ${pixel[0]}, ${pixel[1]}` : 'Move the mouse over a view'}
          {pinned && ' (pinned)'}
        </b>
        <button
          onClick={() => useSegmentationStore.getState().setPinnedPixel(pinned ? null : pixel)}
          disabled={!pixel}
          style={{ fontSize: 11, padding: '1px 8px', cursor: 'pointer', borderRadius: 4,
            border: `1px solid ${theme.gray300}`, background: pinned ? theme.primaryPale : 'transparent',
            color: theme.gray800 }}
        >
          {pinned ? 'Unpin' : 'Pin'}
        </button>
        <button
          onClick={() => useSegmentationStore.getState().toggleSeriesInfo()}
          style={{ border: 'none', background: 'transparent', cursor: 'pointer', fontSize: 15, color: theme.gray800 }}
          aria-label="Close"
        >
          ×
        </button>
      </div>
      <div style={{ padding: '8px 12px 10px' }}>
        {error && <div style={{ color: theme.alert }}>{error}</div>}
        {!data && !error && <div style={{ color: theme.gray500 }}>Loading...</div>}
        {data && perDate && (
          <>
            <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginBottom: 2 }}>
              <span style={{ color: theme.gray500 }}>{s2 ? 'Reflectance' : perDate.name}</span>
              {lines.map((l) => <span key={l.name} style={{ color: l.colour, fontWeight: 600 }}>{l.name}</span>)}
            </div>
            <svg width={WIDTH - 24} height={chartHeight} onClick={pickDate} style={{ cursor: 'pointer', display: 'block' }}>
              {axis([[0, '0'], [top / 2, (top / 2).toFixed(s2 ? 2 : 0)], [top, top.toFixed(s2 ? 2 : 0)]], yTop)}
              {currentLine}
              {lines.map((l) => (
                <g key={l.name}>
                  <path d={path(l.values, yTop)} fill="none" stroke={l.colour} strokeWidth={1.4} />
                  {l.values.map((v, k) => v !== null && (
                    <circle key={k} cx={xOf(k)} cy={yTop(v)} r={1.8} fill={l.colour} />
                  ))}
                </g>
              ))}
            </svg>
            {indices.length > 0 && (
              <>
                <div style={{ display: 'flex', gap: 10, marginTop: 6, marginBottom: 2 }}>
                  <span style={{ color: theme.gray500 }}>Indices</span>
                  {indices.map((l) => <span key={l.name} style={{ color: l.colour, fontWeight: 600 }}>{l.name}</span>)}
                </div>
                <svg width={WIDTH - 24} height={chartHeight} onClick={pickDate} style={{ cursor: 'pointer', display: 'block' }}>
                  {axis([[-1, '-1'], [0, '0'], [1, '1']], yIndex)}
                  {currentLine}
                  {indices.map((l) => (
                    <g key={l.name}>
                      <path d={path(l.values, yIndex)} fill="none" stroke={l.colour} strokeWidth={1.6} />
                      {l.values.map((v, k) => v !== null && (
                        <circle key={k} cx={xOf(k)} cy={yIndex(v)} r={2.2} fill={l.colour} />
                      ))}
                    </g>
                  ))}
                </svg>
              </>
            )}
          </>
        )}
        {data && (
          <>
            <div style={{ color: theme.gray500, marginTop: 6, marginBottom: 2 }}>Class on each date</div>
            <svg width={WIDTH - 24} height={30} onClick={pickDate} style={{ cursor: 'pointer', display: 'block' }}>
              {series.map((id, k) => {
                const label = labels[k];
                const colour = label ? classes[label.c].colour : null;
                return (
                  <g key={id}>
                    <rect
                      x={xOf(k) - 5} y={3} width={10} height={14} rx={2}
                      fill={colour ? `rgb(${colour[0]}, ${colour[1]}, ${colour[2]})` : 'none'}
                      fillOpacity={label?.user ? 1 : 0.4}
                      stroke={k === timeIndex ? theme.primary : theme.gray400}
                      strokeWidth={k === timeIndex ? 2 : 0.8}
                      strokeDasharray={label ? undefined : '2 2'}
                    >
                      <title>{`${seriesDates[k]}: ${label ? `${classes[label.c].name}${label.user ? '' : ' (AI)'}` : 'no label'}`}</title>
                    </rect>
                  </g>
                );
              })}
              <text x={PLOT.left} y={28} fontSize={9} fill={theme.gray500}>{seriesDates[0]}</text>
              <text x={PLOT.left + plotWidth} y={28} fontSize={9} fill={theme.gray500} textAnchor="end">
                {seriesDates[seriesDates.length - 1]}
              </text>
            </svg>
          </>
        )}
        {shared.map((source) => (
          <div key={source.name} style={{ marginTop: 6 }}>
            <div style={{ color: theme.gray500, marginBottom: 2 }}>
              {source.name}, the same on every date ({source.values.length} values)
            </div>
            {source.values.length >= 16 ? (
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(32, 1fr)', gap: 1 }}>
                {source.values.map((v, i) => (
                  <div key={i} title={`${source.name}.B${i + 1}: ${v}`}
                    style={{ height: 10, background: diverging(v, Math.max(...source.values.map(Math.abs), 1)) }} />
                ))}
              </div>
            ) : (
              <div style={{ fontVariantNumeric: 'tabular-nums' }}>
                {source.values.map((v, i) => `B${i + 1} ${v}`).join(', ')}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
};

export default SeriesInfoPanel;
