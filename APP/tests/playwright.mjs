// The one place a node browser test gets Playwright.
//
// PLAYWRIGHT_CORE is the Factory venv's playwright-core package:
//   <venv>/lib/python3.*/site-packages/playwright/driver/package
// The runner's jail sets it for browser jobs. The browser is always the jail's
// /usr/bin/chromium, headless-capable and sandboxless, so no test names its own.
import {createRequire} from 'node:module';

const VENV_PLAYWRIGHT_CORE = '<venv>/lib/python3.*/site-packages/playwright/driver/package';

let core;
function playwrightCore() {
  if (core) return core;
  const path = process.env.PLAYWRIGHT_CORE;
  if (!path) {
    throw new Error(
      `PLAYWRIGHT_CORE is not set: point it at the Factory venv's playwright-core package (${VENV_PLAYWRIGHT_CORE})`);
  }
  core = createRequire(import.meta.url)(path);
  return core;
}

// Launch the jail's Chromium. Callers may pass page options (headless, proxy...),
// never a browser path or sandbox flag: those are the same everywhere.
export function launch(options = {}) {
  return playwrightCore().chromium.launch({
    ...options,
    executablePath: '/usr/bin/chromium',
    args: ['--no-sandbox'],
  });
}
