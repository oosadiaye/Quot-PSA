# Phone and tablet audit - 2026-11-28

Method: `frontend/e2e/audit/responsive-audit.spec.ts` (run with `E2E_AUDIT=1`) opens every navigable screen (135 routes) at a
390x844 phone and an 820x1180 tablet and measures, per screen: content cut off at the right edge (the page hides sideways
scroll, so overflow is clipped rather than scrollable), buttons/inputs/tabs under 36px, and text under 12px. It judges nothing;
it writes `e2e/.audit/results.json`.

| | Phone before | Phone after | Tablet before | Tablet after |
|---|---|---|---|---|
| Screens with content cut off | 41 | 0 | 3 | 0 |
| Small tap targets (total) | 922 | ~220 | 1172 | ~630 |
| Screens with text under 12px | 79 | 10 | 77 | 10 |

## What caused it
- Inline-styled rows (a title beside its toolbar, a row of cards) that cannot wrap, and grids with a fixed column count.
- Top bar and form controls sized for a mouse.
- The compact ledger grid and table tools forcing 10-11px text with `!important`.

## What changed
- `src/styles/mobile-fixes.css`: pattern repairs (wrap, stat grids, form grids, controls, text floor) inside width/pointer queries; desktop untouched.
- `SettingsLayout`: tighter padding on phones.

## Not done / limits
- Remaining small targets are mostly native checkboxes (16px) and a few inline-styled buttons; the audit threshold is 36px.
- Remaining 10 screens with sub-12px text are chart labels and badges outside tables.
- Measured in Chromium emulation only. Not tested on a real phone or tablet, in landscape, with the software keyboard open, or
  with Safari/iOS quirks (100vh, date inputs).
- Tablet top bar: more menu items fall under "More" at 820px (the bar no longer overlaps).
- No per-screen redesign: wide tables still scroll sideways inside their frame.
