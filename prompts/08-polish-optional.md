# Phase 8 (optional): Polish

Pick the items you want and delete the rest before pasting.

---

Read `CLAUDE.md` and `docs/ARCHITECTURE.md`. Plan mode first. Each item goes in its own commit.

1. **Image → mosaic import** in the designer:
   - upload a PNG or JPG; choose a target area, threshold or dithering (Floyd–Steinberg, ordered), and brightness/contrast;
   - map to the 8 grey levels using per-cell 2-colour quantisation, since a mosaic cell has one fg and one bg colour;
   - preview, then apply as one undo step.
   Decode PNG with the stdlib (zlib) in Python, or let the browser decode with canvas and send the pixels (simpler: do that).
2. **Screen-diff sending:**
   - `Session.show()` compares the target page with the session's emulated screen;
   - it sends only the changed rows or runs when that is smaller than a full redraw;
   - a property test proves the result is identical.
3. **Windows launcher:**
   - `Minitel Studio.bat` (or a PowerShell script) on Windows, and `Minitel Studio.command` on macOS
     (double-clickable; document the Gatekeeper "Open anyway" step), each creating or updating the venv on first run;
   - a menu: Designer / Virtual Minitel / Serve service / Terminal / Probe.
   - Optionally a PyInstaller build documented in DECISIONS.md. Weigh its cost against the launcher's simplicity.
4. **Session recorder:** `--record session.jsonl`, which logs timestamped TX/RX bytes and events, and `mts replay` to re-render the session in the virtual Minitel.
5. **Telnet/TCP transport** for third-party emulators, documented in `docs/SERVICES.md`.
6. **Docs pass:** README quick start with screenshots, plus `docs/SERVICES.md` and `docs/HARDWARE.md` brought up to date.

Branch `phase-8-polish`.
