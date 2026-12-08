// On a touch phone every control takes a tap anywhere in at least 44 x 44 px (DESIGN.md, Touch).
// Desktop is drawn the same; these run only as a touch phone.
const { test, expect } = require('@playwright/test');

test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });

// Taps at the centre and at the edges of a 44 px square around the box must land on the
// control (the box itself, or its `part`), or on a label that toggles it
async function expectTapTarget(box, name, part) {
  const missed = await box.evaluate((outer, part) => {
    const el = part ? outer.querySelector(part) : outer;
    outer.scrollIntoView({ block: 'center' });
    const box = outer.getBoundingClientRect();
    const cx = box.left + box.width / 2, cy = box.top + box.height / 2, reach = 21.5;
    const takes = (hit) => hit && (hit === el || el.contains(hit) || hit === el.control || hit.closest('label')?.control === el);
    return [[cx, cy], [cx - reach, cy], [cx + reach, cy], [cx, cy - reach], [cx, cy + reach]]
      .filter(([x, y]) => !takes(document.elementFromPoint(x, y)))
      .map(([x, y]) => `(${Math.round(x)}, ${Math.round(y)}) hits ${document.elementFromPoint(x, y)?.outerHTML.slice(0, 60)}`);
  }, part);
  expect(missed, `${name}: edges of its 44 px square that miss it`).toEqual([]);
}

async function expectAll(controls, name, part) {
  await expect(controls.first()).toBeVisible();
  const count = await controls.count();
  for (let i = 0; i < count; i++) {
    if (await controls.nth(i).isVisible()) await expectTapTarget(controls.nth(i), `${name} ${i + 1}`, part);
  }
}

test('GIF pager page numbers', async ({ page }) => {
  await page.goto('/library');
  await page.getByTestId('page-size').selectOption('60');
  await expectAll(page.locator('#gpages button'), 'page number');
});

// The name link's ::after spans its whole row, so the row is what a finger hits
test('plugin name links on the Control page', async ({ page }) => {
  await page.goto('/');
  await expectAll(page.locator('.plugin'), 'plugin link', '.plugin-link');
});

// A form checkbox's own label, which toggles it, is its 44 px row
test('Settings form checkboxes', async ({ page }) => {
  await page.goto('/settings');
  await expectAll(page.locator('.form .field:has(> input[type=checkbox]) > label'), 'checkbox');
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
});
