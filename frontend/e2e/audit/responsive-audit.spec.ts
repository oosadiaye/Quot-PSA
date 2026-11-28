/**
 * Responsive audit: opens every navigable screen at phone and tablet sizes and measures what a person would trip over -
 * the page scrolling sideways, content wider than the screen, tap targets too small to hit, text too small to read.
 *
 * It judges nothing; it writes e2e/.audit/results.json for a human (or the fix pass) to read. Off unless E2E_AUDIT=1,
 * because it visits ~140 screens twice and is not a regression test.
 */
import * as fs from 'node:fs';
import * as path from 'node:path';
import { fileURLToPath } from 'node:url';
import { test } from '../fixtures/auth';

const here = path.dirname(fileURLToPath(import.meta.url));
const OUT_DIR = path.resolve(here, '../.audit');
const NAV = path.resolve(here, '../../src/config/navigation.ts');

const SIZES = [
  { name: 'phone', width: 390, height: 844 },
  { name: 'tablet', width: 820, height: 1180 },
];
const EXTRA = [
  '/', '/accounting/new', '/procurement/requisitions/new', '/procurement/orders/new', '/procurement/requisitions',
  '/procurement/orders', '/budget/appropriations/new', '/settings/dimensions', '/settings/accounting',
  '/staff-advances', '/revenue-admin', '/legal', '/internal-audit', '/results', '/transparency', '/integrations',
];
const MIN_TAP = 36;     // px; WCAG 2.2 asks 24, Apple/Google guidance 44 - 36 flags the clearly hard ones
const MIN_TEXT = 12;    // px

function routes(): string[] {
  const src = fs.readFileSync(NAV, 'utf8');
  const found = [...src.matchAll(/path:\s*'(\/[^':]*)'/g)].map((m) => m[1]);
  return [...new Set([...found, ...EXTRA])].sort();
}

interface Finding {
  route: string;
  size: string;
  landedOn: string;
  sidewaysPx: number;
  wide: string[];
  smallTargets: number;
  targetSamples: string[];
  smallText: number;
  note?: string;
}

/** Runs in the page: what overflows, what is too small. Kept free of closures over Node values. */
function measure(limits: { tap: number; text: number }) {
  const vw = window.innerWidth;
  const describe = (el: Element) => {
    const e = el as HTMLElement;
    const cls = typeof e.className === 'string' ? e.className.trim().split(/\s+/).slice(0, 2).join('.') : '';
    const label = (e.getAttribute('aria-label') || e.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 28);
    return `${e.tagName.toLowerCase()}${cls ? '.' + cls : ''}${label ? ` "${label}"` : ''}`;
  };
  const visible = (el: Element) => {
    const r = (el as HTMLElement).getBoundingClientRect();
    if (r.width === 0 || r.height === 0) return false;
    const cs = getComputedStyle(el as HTMLElement);
    return cs.visibility !== 'hidden' && cs.display !== 'none' && cs.opacity !== '0';
  };
  const insideScroller = (el: Element) => {
    for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
      const o = getComputedStyle(p).overflowX;
      if ((o === 'auto' || o === 'scroll') && p.scrollWidth > p.clientWidth - 1 && p.getBoundingClientRect().right <= vw + 2) return true;
      if (o === 'hidden' && p.getBoundingClientRect().right <= vw + 2) return true;
    }
    return false;
  };

  const sideways = Math.max(0, document.documentElement.scrollWidth - vw);
  const wide: string[] = [];
  document.querySelectorAll('body *').forEach((el) => {
    if (wide.length >= 4 || !visible(el)) return;
    const r = (el as HTMLElement).getBoundingClientRect();
    if (r.right > vw + 2 && r.left < vw && !insideScroller(el) && getComputedStyle(el).position !== 'fixed') {
      wide.push(`${describe(el)} → ${Math.round(r.right)}px`);
    }
  });

  let smallTargets = 0;
  const targetSamples: string[] = [];
  document.querySelectorAll('button, a[href], [role="button"], input:not([type="hidden"]), select, textarea, [role="tab"]').forEach((el) => {
    if (!visible(el)) return;
    const r = (el as HTMLElement).getBoundingClientRect();
    if (r.right < 0 || r.left > vw) return;
    if (r.height < limits.tap || r.width < limits.tap) {
      // A text link inside a sentence is allowed to be short; a button, input or tab is not.
      const inline = el.tagName === 'A' && getComputedStyle(el).display === 'inline';
      if (inline) return;
      smallTargets += 1;
      if (targetSamples.length < 4) targetSamples.push(`${describe(el)} ${Math.round(r.width)}×${Math.round(r.height)}`);
    }
  });

  let smallText = 0;
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    const t = n.textContent?.trim();
    const el = n.parentElement;
    if (!t || !el || !visible(el)) continue;
    if (parseFloat(getComputedStyle(el).fontSize) < limits.text) smallText += 1;
  }
  return { sideways, wide, smallTargets, targetSamples, smallText };
}

test.describe('responsive audit', () => {
  test.skip(!process.env.E2E_AUDIT, 'set E2E_AUDIT=1 to run the responsive audit');

  test('every screen at phone and tablet size', async ({ authedPage: page }) => {
    test.setTimeout(45 * 60_000);
    fs.mkdirSync(OUT_DIR, { recursive: true });
    const list = routes();
    const results: Finding[] = [];

    for (const size of SIZES) {
      await page.setViewportSize({ width: size.width, height: size.height });
      for (const route of list) {
        const f: Finding = { route, size: size.name, landedOn: '', sidewaysPx: 0, wide: [], smallTargets: 0, targetSamples: [], smallText: 0 };
        try {
          await page.goto(route, { waitUntil: 'domcontentloaded', timeout: 30_000 });
          await page.waitForLoadState('networkidle', { timeout: 6_000 }).catch(() => undefined);
          await page.waitForTimeout(500);
          f.landedOn = new URL(page.url()).pathname;
          const m = await page.evaluate(measure, { tap: MIN_TAP, text: MIN_TEXT });
          f.sidewaysPx = m.sideways;
          f.wide = m.wide;
          f.smallTargets = m.smallTargets;
          f.targetSamples = m.targetSamples;
          f.smallText = m.smallText;
          if (m.sideways > 2) {
            await page.screenshot({ path: path.join(OUT_DIR, `${size.name}${route.replace(/\//g, '_') || '_root'}.png`), fullPage: false });
          }
        } catch (e) {
          f.note = `not measured: ${(e as Error).message.split('\n')[0]}`;
        }
        results.push(f);
      }
    }
    fs.writeFileSync(path.join(OUT_DIR, 'results.json'), JSON.stringify(results, null, 1));
    const bad = results.filter((r) => r.sidewaysPx > 2);
    console.log(`audited ${results.length} screen views; ${bad.length} scroll sideways`);
  });
});
