// One clock for everything that blinks: the editor canvas and the Virtual Minitel blink together.
//
// The phase comes from the wall clock (shown for spec.blink.shownMs, then hidden for
// spec.blink.hiddenMs: 1 s each, PROTOCOL.md §9 [V]), so every view agrees on it. A single timer
// fires at each change of phase and calls every listener; each listener redraws only its
// blinking cells.

let timings = null;
const listeners = new Set();
let timer = null;

// True while blinking cells are hidden.
export function blinkHidden(spec, now = Date.now()) {
  const { shownMs, hiddenMs } = spec.blink;
  return now % (shownMs + hiddenMs) >= shownMs;
}

// Call fn(hidden) at every change of phase.
export function onBlink(spec, fn) {
  timings = spec.blink;
  listeners.add(fn);
  if (timer === null) schedule();
}

function schedule() {
  const { shownMs, hiddenMs } = timings;
  const t = Date.now() % (shownMs + hiddenMs);
  const wait = (t < shownMs ? shownMs - t : shownMs + hiddenMs - t) + 1; // just past the change
  timer = setTimeout(() => {
    const hidden = blinkHidden({ blink: timings });
    for (const fn of listeners) fn(hidden);
    schedule();
  }, wait);
}
