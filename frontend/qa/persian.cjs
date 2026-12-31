// Run with playwright-core and installed Chrome against a disposable seeded preview.
const assert = require("node:assert/strict");
const { chromium } = require("playwright-core");
const [, , origin, chat, run] = process.argv;
const sample = "… ۱۲۳، می‌خواهم سَلام\nEnglish AgentForge";
const direction = locator => locator.evaluate(el => getComputedStyle(el).direction);

async function verify(browser, width, theme) {
  const context = await browser.newContext({
    viewport: { width, height: 900 }, colorScheme: theme,
    permissions: ["clipboard-read", "clipboard-write"],
  });
  const page = await context.newPage();
  page.setDefaultTimeout(12000);
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.route("**/*", route => new URL(route.request().url()).origin === origin
    ? route.continue() : route.abort());
  await page.goto(origin + "/#/chat/" + chat);
  const input = page.locator(".chat__input");
  await input.waitFor();
  await input.fill("English فارسی");
  assert.equal(await direction(input), "ltr");
  await input.selectText();
  await page.evaluate(value => navigator.clipboard.writeText(value), sample);
  await input.press("ControlOrMeta+v");
  assert.equal(await input.inputValue(), sample);
  assert.equal(await direction(input), "rtl");
  await input.evaluate(el => el.setSelectionRange(el.value.length - 3, el.value.length - 3));
  await input.press("Shift+ArrowLeft");
  assert.equal(await input.evaluate(e => e.selectionEnd - e.selectionStart), 1);
  await input.selectText();
  await input.press("ControlOrMeta+c");
  assert.equal((await page.evaluate(() => navigator.clipboard.readText())).replaceAll("\r", ""), sample);
  await input.fill("آزمایش");
  await input.press("Tab");
  assert.equal(await page.evaluate(() => document.activeElement.tagName), "BUTTON");
  await input.fill("");
  await page.reload();
  const msg = page.locator(".msg__text").first();
  await msg.waitFor();
  assert.equal(await direction(msg), "rtl");
  assert.equal(await direction(page.locator("html")), "ltr");
  if (width === 1440 && theme === "light") {
    await input.fill("خروجی را مرحله به مرحله بنویس");
    await input.press("Enter");
    const streaming = page.locator(".msg__bubble--streaming p").first();
    await streaming.waitFor();
    assert.equal(await direction(streaming), "rtl");
    await streaming.waitFor({ state: "detached" });
    await page.reload();
    await page.getByText("خروجی را مرحله به مرحله بنویس", { exact: true }).last().waitFor();
  }
  await page.goto(origin + "/#/runs/" + run);
  const answer = page.locator(".result .answer");
  await answer.waitFor();
  const first = answer.locator("p").first();
  assert.equal(await direction(first), "rtl");
  assert.equal(await direction(answer.locator("p").nth(1)), "ltr");
  assert.equal(await direction(answer.locator("pre")), "ltr");
  assert.equal(await direction(answer.locator("td").first()), "rtl");
  assert.equal(await direction(answer.locator("td").last()), "ltr");
  assert.equal(await direction(page.locator("#run-task")), "rtl");
  assert.ok(await first.evaluate(async el => {
    const style = getComputedStyle(el);
    const fonts = await document.fonts.load("400 16px Vazir", el.textContent);
    return style.fontFamily.includes("Vazir") && ["start", "right"].includes(style.textAlign)
      && fonts.some(face => face.status === "loaded");
  }));
  await first.scrollIntoViewIfNeeded();
  await page.waitForTimeout(450);
  await page.screenshot({ path: "persian-" + width + "-" + theme + ".png" });
  for (const el of [page.locator("html"), answer, first]) {
    assert.ok(await el.evaluate(e => e.scrollWidth <= e.clientWidth + 1), "overflow " + el);
  }
  assert.deepEqual(errors, []);
  console.log(width, theme, "passed");
  await context.close();
}

(async () => {
  const browser = await chromium.launch({ channel: "chrome" });
  try {
    for (const width of [1440, 390]) {
      for (const theme of ["light", "dark"]) await verify(browser, width, theme);
    }
  } finally {
    await browser.close();
  }
})();
