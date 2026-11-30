/**
 * Brightness and gamma of one view, in a small panel that opens over the
 * view. Auto asks the server for a stretch that suits the image, and keeps
 * doing so for each image until a slider is moved.
 */

import React from 'react';
import { useSegmentationStore } from '../../stores/segmentationStore';
import { BRIGHTNESS_MAX, GAMMA_MAX, GAMMA_MIN, stretchOf } from '../../stores/segmentation/filterSlice';
import { useTheme } from '../../contexts/ThemeContext';

interface ViewStretchControlsProps {
  view: string;
  imageId: string;
  onClose: () => void;
}

const stop = (e: React.SyntheticEvent) => e.stopPropagation();

const ViewStretchControls: React.FC<ViewStretchControlsProps> = ({ view, imageId, onClose }) => {
  const { theme } = useTheme();
  const stretch = useSegmentationStore((s) => stretchOf(s, view));
  const setStretch = useSegmentationStore((s) => s.setStretch);
  const autoStretch = useSegmentationStore((s) => s.autoStretch);

  const panel: React.CSSProperties = {
    position: 'absolute',
    top: '44px',
    right: '8px',
    width: '200px',
    zIndex: 1001,
    padding: '10px 12px',
    boxSizing: 'border-box',
    backgroundColor: theme.panelBg,
    border: `1px solid ${theme.panelBorder}`,
    borderRadius: '6px',
    boxShadow: '0 4px 12px rgba(0, 0, 0, 0.25)',
    color: theme.inputText,
    fontSize: '12px',
    cursor: 'default',
  };
  const row: React.CSSProperties = { display: 'flex', justifyContent: 'space-between', alignItems: 'center', margin: '6px 0 2px' };
  const button = (active: boolean): React.CSSProperties => ({
    flex: 1,
    height: '26px',
    fontSize: '12px',
    fontFamily: 'inherit',
    borderRadius: '5px',
    cursor: 'pointer',
    border: `1px solid ${active ? theme.primary : theme.buttonSecondaryBorder}`,
    backgroundColor: active ? theme.primary : theme.buttonSecondaryBg,
    color: active ? theme.buttonPrimaryText : theme.buttonSecondaryText,
  });

  return (
    <div
      style={panel}
      data-testid={`stretch-${view}`}
      onClick={stop}
      onMouseDown={stop}
      onPointerDown={stop}
      onWheel={stop}
    >
      <div style={{ ...row, marginTop: 0 }}>
        <strong>{view}</strong>
        <button type="button" onClick={onClose} title="Close" aria-label="Close"
          style={{ border: 'none', background: 'none', color: 'inherit', cursor: 'pointer', fontSize: '14px', padding: 0 }}>
          &times;
        </button>
      </div>

      <div style={row}><span>Brightness</span><span>{stretch.brightness}%</span></div>
      <input type="range" aria-label={`Brightness of ${view}`} style={{ width: '100%' }}
        min={0} max={BRIGHTNESS_MAX} step={5} value={stretch.brightness}
        onChange={(e) => setStretch(view, { brightness: Number(e.target.value) })} />

      <div style={row}><span>Gamma</span><span>{stretch.gamma.toFixed(2)}</span></div>
      <input type="range" aria-label={`Gamma of ${view}`} style={{ width: '100%' }}
        min={GAMMA_MIN} max={GAMMA_MAX} step={0.05} value={stretch.gamma}
        onChange={(e) => setStretch(view, { gamma: Number(e.target.value) })} />

      <div style={{ display: 'flex', gap: '6px', marginTop: '10px' }}>
        <button type="button" style={button(stretch.auto)} aria-pressed={stretch.auto}
          title="Clip the brightest 1% and put the median at mid-grey, again for each image"
          onClick={() => { void autoStretch(view, imageId); }}>
          Auto
        </button>
        <button type="button" style={button(false)} title="Back to the view as configured"
          onClick={() => setStretch(view, { brightness: 100, gamma: 1 })}>
          Reset
        </button>
      </div>
    </div>
  );
};

export default ViewStretchControls;
