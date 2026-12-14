// Tool shortcuts: Alt+letter on Windows, ⌥+letter on a Mac. Pure functions (no DOM), so
// tests/test_designer_js.py can run them under node.
//
// Keys are matched by event.code (the key's place on the keyboard), not event.key: on a Mac,
// Option+T gives the key "†", and some Option keys are dead keys (accents).
//
// The letters (DECISIONS.md 2026-12-14): T and B as asked. C, E and I were asked for the
// Character brush, the Eraser and the Eyedropper, but on a Mac ⌥C types ç and ⌥E and ⌥I start
// é and ê, which the Text tool must keep typing. So those three use H, X and P, whose ⌥
// characters (˙ ≈ π) the Minitel cannot show. Every letter was checked with real key presses in
// Edge on Windows (tools/shortcut_check.py): none is taken by the browser once the page calls
// preventDefault().
export const TOOL_KEYS = {
  text: "KeyT",
  brush: "KeyB",
  charbrush: "KeyH",
  eraser: "KeyX",
  eyedropper: "KeyP",
};

// Alt+O (⌥O) shows or hides the tracing image (DECISIONS.md 2026-12-14, "Alt+O"). Edge on
// Windows leaves it to the page even without preventDefault(); on a UK or US Mac ⌥O types ø,
// which the Minitel cannot show.
export const TRACE_KEY = "KeyO";

// Alt/Option alone: Ctrl+Alt is AltGr on Windows (it types characters such as é), and with Shift
// or ⌘ the browser's own shortcuts stay.
function altOnly(event) {
  return event.altKey && !event.ctrlKey && !event.metaKey && !event.shiftKey;
}

// The tool an Alt/Option+letter key selects, or null.
export function toolForKey(event) {
  if (!altOnly(event)) return null;
  for (const [tool, code] of Object.entries(TOOL_KEYS)) {
    if (event.code === code) return tool;
  }
  return null;
}

// Whether the key is Alt+O (⌥O), the tracing image's Show.
export function isTraceKey(event) {
  return altOnly(event) && event.code === TRACE_KEY;
}

// "Alt+O" on Windows and Linux, "⌥O" on a Mac, for a key code such as "KeyO".
export function keyLabel(code, mac) {
  const letter = code.slice(3);
  return mac ? `⌥${letter}` : `Alt+${letter}`;
}

export function isMacPlatform(platform) {
  return /mac|iphone|ipad/i.test(platform || "");
}

// "Alt+T" on Windows and Linux, "⌥T" on a Mac.
export function shortcutLabel(tool, mac) {
  return keyLabel(TOOL_KEYS[tool], mac);
}

// A tool button's tooltip: "Text (Alt+T): click to place the caret, then type".
export function toolTitle(name, tool, description, mac) {
  return `${name} (${shortcutLabel(tool, mac)})${description ? `: ${description}` : ""}`;
}
