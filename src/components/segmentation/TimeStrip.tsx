/**
 * The dates of a time series, under the views
 *
 * One cell per date: its thumbnail, the date, a bar of the classes painted
 * on it and a dot while it has unsaved changes. A cell is faded until the
 * views of that date are cached, so stepping to it is instant. The dates
 * a held brush stroke will paint are highlighted.
 *
 * It also starts fetching the views of all dates, nearest first.
 */

import React, { useEffect, useMemo, useState } from 'react';
import { useShallow } from 'zustand/react/shallow';
import { useTheme } from '../../contexts/ThemeContext';
import { useSegmentationStore } from '../../stores/segmentationStore';
import { appUrls } from '../../services/http';
import { isCached, nearestFirst, onViewCached, prefetch } from '../../segmentation/map/viewCache';
import { stepTime } from '../../segmentation/map/painter';
import { tooltip } from '../../segmentation/input/shortcuts';

export const TIME_STRIP_HEIGHT = 92;

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/** "2020-06-25" as "25 Jun"; anything else as it is */
const shortDate = (date: string) => {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(date);
  return m ? `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]}` : date;
};

/** Proportions of the painted classes, as a CSS gradient */
const classBar = (counts: { [c: number]: number; total: number }, colours: string[]) => {
  if (!counts.total) return 'transparent';
  let at = 0;
  const stops: string[] = [];
  colours.forEach((colour, c) => {
    const n = counts[c] ?? 0;
    if (!n) return;
    const end = at + (100 * n) / counts.total;
    stops.push(`${colour} ${at}% ${end}%`);
    at = end;
  });
  return `linear-gradient(to right, ${stops.join(', ')})`;
};

interface TimeStripProps {
  left: number;
  right: number;
}

const TimeStrip: React.FC<TimeStripProps> = ({ left, right }) => {
  const { theme } = useTheme();
  const { series, seriesDates, timeIndex, seriesDocs, dirtyDates, sweep, classes, seriesInfoOpen } =
    useSegmentationStore(useShallow((s) => ({
      series: s.series, seriesDates: s.seriesDates, timeIndex: s.timeIndex, seriesDocs: s.seriesDocs,
      dirtyDates: s.dirtyDates, sweep: s.sweep, classes: s.classes, seriesInfoOpen: s.seriesInfoOpen,
    })));
  // Redraw the class bars when any date's mask changes
  useSegmentationStore((s) => s.seriesRevision);
  const viewNames = useSegmentationStore(useShallow((s) => s.getCurrentViews().map((v) => v.name)));
  const [, setCachedTick] = useState(0);

  useEffect(() => onViewCached(() => setCachedTick((n) => n + 1)), []);

  // Fetch the views of every date, nearest to the one on screen first
  useEffect(() => {
    if (series && timeIndex >= 0) prefetch(nearestFirst(series, timeIndex), viewNames);
  }, [series, timeIndex, viewNames]);

  const colours = useMemo(
    () => classes.map((c) => `rgb(${c.colour[0]}, ${c.colour[1]}, ${c.colour[2]})`),
    [classes],
  );

  if (!series) return null;
  const lo = sweep ? Math.min(sweep.from, sweep.to) : -1;
  const hi = sweep ? Math.max(sweep.from, sweep.to) : -1;

  const arrow = (delta: number, label: string, command: 'prev_date' | 'next_date') => (
    <button
      onClick={() => stepTime(delta)}
      disabled={delta < 0 ? timeIndex <= 0 : timeIndex >= series.length - 1}
      style={{
        flex: '0 0 28px', height: 56, border: `1px solid ${theme.toolbarBorder}`, borderRadius: 6,
        background: 'transparent', color: theme.toolbarText, cursor: 'pointer', fontSize: 16,
      }}
      {...tooltip(delta < 0 ? 'Previous date' : 'Next date', command)}
    >
      {label}
    </button>
  );

  return (
    <div
      className="time-strip"
      style={{
        position: 'fixed', left, right, bottom: 60, height: TIME_STRIP_HEIGHT,
        background: theme.toolbarBgLight, borderTop: `1px solid ${theme.toolbarBorder}`,
        display: 'flex', flexDirection: 'column', padding: '4px 10px 6px', boxSizing: 'border-box',
        zIndex: 900, userSelect: 'none',
      }}
    >
      <div style={{
        display: 'flex', justifyContent: 'space-between', alignItems: 'center',
        fontSize: 11, color: theme.toolbarText, opacity: 0.85, height: 18,
      }}>
        <span>
          <b>{seriesDates[timeIndex]}</b>
          <span style={{ opacity: 0.7 }}>
            {'  '}date {timeIndex + 1} of {series.length}
            {dirtyDates.length > 0 && `, ${dirtyDates.length} unsaved`}
          </span>
        </span>
        <span style={{ opacity: 0.75 }}>
          {sweep
            ? `Release to paint ${hi - lo + 1} dates`
            : 'Alt + wheel: step through the dates. Hold the brush and scroll to paint across them.'}
        </span>
        <button
          onClick={() => useSegmentationStore.getState().toggleSeriesInfo()}
          style={{
            fontSize: 11, padding: '1px 8px', borderRadius: 4, cursor: 'pointer',
            border: `1px solid ${theme.toolbarBorder}`, color: theme.toolbarText,
            background: seriesInfoOpen ? theme.toolbarActive : 'transparent',
          }}
          {...tooltip('Show the values of a pixel on every date', 'series_info')}
        >
          Pixel series
        </button>
      </div>
      <div style={{ display: 'flex', gap: 4, alignItems: 'stretch', flex: 1, minHeight: 0 }}>
        {arrow(-1, '‹', 'prev_date')}
        <div style={{ display: 'flex', gap: 3, flex: 1, minWidth: 0, overflowX: 'auto' }}>
          {series.map((id, k) => {
            const current = k === timeIndex;
            const inSweep = k >= lo && k <= hi;
            const cached = isCached(id, viewNames);
            const counts = seriesDocs[id]?.counts() ?? { total: 0 };
            const thumbnail = `${appUrls().main}api/v1/images/${encodeURIComponent(id)}/thumbnail`;
            return (
              <div
                key={id}
                onClick={() => useSegmentationStore.getState().goToDate(k)}
                title={`${seriesDates[k]}${counts.total ? `, ${counts.total} pixels painted` : ''}`}
                style={{
                  flex: '1 1 0', minWidth: 46, maxWidth: 110, position: 'relative', cursor: 'pointer',
                  borderRadius: 5, overflow: 'hidden',
                  outline: current ? `2px solid ${theme.primary}` : inSweep ? `2px solid ${theme.accent}` : 'none',
                  outlineOffset: -2,
                  background: inSweep ? theme.accent : 'rgba(0, 0, 0, 0.22)',
                }}
              >
                <div style={{
                  position: 'absolute', inset: '0 0 18px 0',
                  backgroundImage: `url(${thumbnail})`,
                  backgroundSize: 'cover', backgroundPosition: 'center',
                  opacity: cached ? 1 : 0.45, transition: 'opacity 0.3s',
                }} />
                <div style={{
                  position: 'absolute', left: 0, right: 0, bottom: 4, height: 14, fontSize: 10, lineHeight: '14px',
                  textAlign: 'center', color: theme.toolbarText, fontWeight: current ? 700 : 400,
                  fontVariantNumeric: 'tabular-nums',
                }}>
                  {shortDate(seriesDates[k])}
                </div>
                <div style={{
                  position: 'absolute', left: 0, right: 0, bottom: 0, height: 4,
                  background: classBar(counts, colours),
                }} />
                {dirtyDates.includes(id) && (
                  <div style={{
                    position: 'absolute', top: 3, right: 3, width: 7, height: 7, borderRadius: '50%',
                    background: theme.alert, boxShadow: '0 0 0 1px rgba(255,255,255,0.8)',
                  }} />
                )}
              </div>
            );
          })}
        </div>
        {arrow(1, '›', 'next_date')}
      </div>
    </div>
  );
};

export default TimeStrip;
