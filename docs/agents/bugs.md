# Known bugs

Bugs spotted while working on other branches and deliberately left alone
there. Raise an issue for any of these when it is worth fixing; when one
is fixed, delete its entry.

Each entry says where it is, what goes wrong, and anything learned about
the fix. Line numbers are as of the branch named in the entry.

---

## Frontend

### Action-info dialogue almost never appears

*Found on `finish-migration`, preserved by the migration.*

The "Before you continue" dialogue (difficulty, notes, complete) is meant
to appear when leaving an image the user worked on. Saving calls
`setMaskChanged(false)`, which also clears `showDialogueBeforeNextImage`
(`src/stores/segmentationStore.ts`, `setMaskChanged`). Enter saves and
then calls `next_image`, and the TopBar arrows save and then navigate, so
by the time either checks the flag it is false. The dialogue only appears
when navigating from the image dropdown with unsaved changes. On that
path the dialogue's "Save and continue" stores the action info and
navigates but does not save the mask; the mask is saved only by the
`sendBeacon` on page unload.

Needs a decision on when the dialogue should show before fixing.

### New-user help popup never fires

*Found on `finish-migration`; not ported.*

`newuser_help_popup` in `segmentation.js` opens Help for a user with no
saved masks who just logged in. `justLoggedIn` is never set true, so it
never runs; if it did, it would throw, since `dialogue_help` is not
defined anywhere. If the feature is wanted, set the flag on login and
call the React Help modal.

### Undo history holds full mask snapshots

*Found on `finish-migration`, preserved by the migration. Performance
rather than correctness.*

History keeps 30 full copies of both the final and user masks. For a
2000×2000 mask that is about 240 MB. Storing the before/after contents
of each stroke's bounding rectangle, with full snapshots only for load,
reset and predict, would cut this to a few MB in normal use.

---

## Backend

### `save_mask` magic-byte check uses `and`

*Found on `finish-migration`. Fixed in #22, which is not merged yet.*

`iris/segmentation/__init__.py`, `save_mask`:
`elif data[0] != 254 and data[-1] != 254:` rejects the upload only when
*both* magic bytes are wrong. It should be `or`. The length check above
it catches most corruption, so impact is low.

### Time spent on an image is never recorded

*Found 2026-11-30.*

`Action.time_spent` (`iris/models.py`) is never written, so the admin pages
and profiles always show 0. The frontend would have to send the time with
each save (it knows when the image was opened).

### `$B1` does not work when `images.path` is a single string

*Found on `part0-remaining`.*

`docs/config.md` says bands of a single image file are `$B1`, `$B2`, ...
`Project.load_from` turns a string `images.path` into
`{"pictures": path}`, so the bands are only found as `$pictures.B1`, and
`$B1` fails with "Unknown band". Either keep a flat lookup for the one-source
case in `iris/expressions.py`, or change the docs.

---

## Tests

### Timing-sensitive tests fail intermittently under the full suite

*Found on `finish-migration`.*

`src/pages/ImagesPage.test.tsx` ("disables export button during export")
and `src/pages/PasswordResetRequestsPage.test.tsx` ("refreshes list after
successful password generation") pass on their own but occasionally fail
when the whole vitest suite runs, which runs test files in parallel. Both
race a mocked `setTimeout` delay against `waitFor`. Use fake timers or
wait on the resulting state instead of elapsed time.

