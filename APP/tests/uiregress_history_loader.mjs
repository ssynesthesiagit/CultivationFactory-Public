// Read-only historical board/card loading for the owner contract bisect.
// Never checks out or edits a historical tree. Dependencies use the current tree.
import {registerHooks} from 'node:module';
function load(url, context, nextLoad) {
  const path = new URL(url).pathname;
  const name = /\/static\/tabletop\/(board|hovercard)\.js$/.exec(path)?.[1];
  const source = name && process.env[`UIREGRESS_${name.toUpperCase()}_SOURCE`];
  if (source) {
    return {format: 'module', shortCircuit: true,
      source};
  }
  return nextLoad(url, context);
}
registerHooks({load});
