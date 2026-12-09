/**
 * Time-series labelling: stepping through dates, a brush stroke swept across
 * dates, one AI model for all dates, saving and the pixel series panel.
 *
 * Needs a project with images.timeseries on and at least six dates per
 * location (scripts/demo_data/ts_01_build.py), so it only runs with
 * CYPRESS_TIMESERIES=1. Use a copy of the project: it saves masks.
 */

const state = (check, timeout = 30000) =>
  cy.window({ timeout }).should((win) => {
    expect(win.__IRIS__, 'debug handle').to.not.equal(undefined);
    check(win.__IRIS__.store.getState());
  }).then((win) => win.__IRIS__.store.getState());

/** Fire mouse or wheel events at a point of the first map, 0 to 1 across the image */
const at = (x, y, fn) => cy.get('.maplibregl-canvas').first().then(($canvas) => {
  const canvas = $canvas[0];
  const win = canvas.ownerDocument.defaultView;
  const box = canvas.getBoundingClientRect();
  const side = Math.min(box.width, box.height);
  const point = { clientX: box.left + box.width / 2 + (x - 0.5) * side, clientY: box.top + box.height / 2 + (y - 0.5) * side };
  fn({
    mouse: (type, buttons, target = canvas) => target.dispatchEvent(new win.MouseEvent(type, { ...point, button: 0, buttons, bubbles: true })),
    wheel: (deltaY, altKey) => canvas.dispatchEvent(new win.WheelEvent('wheel', { ...point, deltaY, altKey, bubbles: true, cancelable: true })),
    win,
  });
});

const painted = (s, k) => s.seriesDocs[s.series[k]].counts().total;

(Cypress.env('TIMESERIES') ? describe : describe.skip)('Labelling a time series', () => {
  beforeEach(() => {
    cy.request('POST', '/api/v1/auth/login', { username: 'admin', password: '123' });
  });

  it('steps, sweeps a stroke across dates, predicts every date and saves', () => {
    cy.visit('/segmentation/');
    state((s) => {
      expect(s.series, 'series').to.not.equal(null);
      expect(s.series.length).to.be.greaterThan(5);
      expect(s.isLoading).to.equal(false);
    }).then((s) => {
      // Start empty, whatever earlier runs saved
      s.series.forEach((id) => s.seriesDocs[id].reset());
      s.goToDate(1);
      s.setCurrentTool('draw');
      s.setToolSize(15);
      s.setCurrentClass(1);
    });
    cy.get('.time-strip').should('be.visible');
    cy.screenshot('timeseries-1-open', { capture: 'viewport' });

    // Alt and the wheel step through the dates
    at(0.5, 0.5, ({ wheel }) => wheel(100, true));
    state((s) => expect(s.timeIndex).to.equal(2));
    at(0.5, 0.5, ({ wheel }) => wheel(-100, true));
    state((s) => expect(s.timeIndex).to.equal(1));

    // Hold the brush on date 1, scroll to date 4 and back to 3, release:
    // dates 1 to 3 have the stroke, 4 is as it was
    at(0.3, 0.3, ({ mouse }) => mouse('mousedown', 1));
    at(0.35, 0.3, ({ mouse, wheel }) => { mouse('mousemove', 1); wheel(100); wheel(100); wheel(100); });
    state((s) => {
      expect(s.timeIndex).to.equal(4);
      expect(s.sweep).to.deep.equal({ from: 1, to: 4 });
    });
    cy.get('.time-strip').screenshot('timeseries-2-sweep');
    at(0.4, 0.3, ({ mouse, wheel }) => { wheel(-100); mouse('mousemove', 1); });
    at(0.4, 0.3, ({ mouse, win }) => mouse('mouseup', 0, win));
    state((s) => {
      expect(s.sweep).to.equal(null);
      expect(painted(s, 0), 'before the sweep').to.equal(0);
      const first = painted(s, 1);
      expect(first, 'date 1').to.be.greaterThan(100);
      expect(painted(s, 2), 'date 2').to.equal(first);
      expect(painted(s, 3), 'date 3').to.equal(first);
      expect(painted(s, 4), 'passed, then left out').to.equal(0);
    });

    // A second class on two dates, then one model for all dates
    state(() => {}).then((s) => { s.setCurrentClass(2); s.goToDate(2); });
    at(0.6, 0.7, ({ mouse }) => mouse('mousedown', 1));
    at(0.7, 0.7, ({ mouse, wheel }) => { mouse('mousemove', 1); wheel(-100); });
    at(0.7, 0.7, ({ mouse, win }) => mouse('mouseup', 0, win));
    cy.get('body').type('a');
    state((s) => {
      expect(s.isLoading).to.equal(false);
      expect(s.confusionMatrix, 'scores').to.not.equal(null);
    }, 120000).then((s) => {
      // Every date has a class on every pixel now
      for (const id of s.series) {
        expect(s.seriesDocs[id].final.indexOf(255), `unlabelled pixel on ${id}`).to.equal(-1);
      }
      expect(s.dirtyDates.length).to.equal(s.series.length);
    });
    cy.screenshot('timeseries-3-predicted', { capture: 'viewport' });

    // The pixel series panel
    cy.get('body').type('y');
    at(0.3, 0.3, ({ mouse }) => mouse('mousemove', 0));
    cy.get('.series-info-panel').should('contain', 'Pixel').and('contain', 'NDVI');
    cy.get('.series-info-panel svg circle').should('have.length.greaterThan', 10);
    cy.screenshot('timeseries-4-series', { capture: 'viewport' });

    // Save every date, reload and find the strokes
    cy.get('body').type('s');
    state((s) => expect(s.dirtyDates).to.deep.equal([]), 60000);
    cy.reload();
    state((s) => {
      expect(s.series).to.not.equal(null);
      expect(s.isLoading).to.equal(false);
      expect(painted(s, 1)).to.be.greaterThan(100);
      expect(painted(s, 4)).to.equal(0);
    });
  });
});
