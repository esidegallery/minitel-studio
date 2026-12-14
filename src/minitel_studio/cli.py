"""The ``mts`` command line (ARCHITECTURE.md §6).

Each subcommand is registered here with its arguments. Commands that later phases will build
are stubs: they print "not implemented yet (phase N)" and exit with status 1, so a script
cannot mistake them for success.

Heavy or hardware-dependent modules (sounddevice, numpy, aiohttp) are imported inside the
command functions, never at the top of this file, so ``mts --help`` is fast and works
without audio hardware.
"""

import argparse
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path

from minitel_studio.version import full_version

EXIT_OK = 0
EXIT_FAILURE = 1
EXIT_USAGE = 2

Handler = Callable[[argparse.Namespace], int]


# --- implemented commands -------------------------------------------------------------------


def cmd_devices(args: argparse.Namespace) -> int:
    from minitel_studio.settings import Settings
    from minitel_studio.transport.devices import (
        AudioUnavailable,
        choose_output,
        format_devices,
        load_sounddevice,
        query_devices,
    )

    config = _config(args, "devices")
    if config is None:
        return EXIT_FAILURE
    try:
        snapshot = query_devices(load_sounddevice())
    except AudioUnavailable as e:
        print(f"mts devices: {e}", file=sys.stderr)
        return EXIT_FAILURE
    settings = Settings()
    saved = settings.output_device()
    chosen, error = None, None
    try:
        chosen = choose_output(snapshot, config.audio.device_out, config.audio.host_api, saved)
    except AudioUnavailable as e:
        error = str(e)
    saved_note = (f"Chosen in the editor: {saved.label()}" if saved else "Chosen in the editor: none")
    saved_note += f" (saved in {settings.path})"
    print(format_devices(snapshot, chosen=chosen, chosen_error=error, saved_note=saved_note), end="")
    return EXIT_OK


def device_choices(snapshot, page: Path) -> str:
    """What ``mts send`` prints when it has no device to play to: the outputs it could use, and
    how to choose one (the editor would open its device list instead)."""
    from minitel_studio.transport.devices import clean_name, list_outputs, preferred_host_api

    shown, hidden = list_outputs(snapshot)
    api_names = {h.index: h.name for h in snapshot.host_apis}
    preferred = preferred_host_api(snapshot)
    lines = [f"Output devices{f' ({preferred.name})' if preferred else ''}:"]
    if not shown:
        lines.append("  (none)")
    for d in shown:
        default = "   <- system default" if d.index == snapshot.default_output else ""
        lines.append(f"  {d.index:>5}  {clean_name(d.name)} ({api_names.get(d.host_api, '?')}){default}")
    if hidden:
        lines.append(f"  ... and {hidden} more under other host APIs: run 'mts devices' to see them.")
    example = str(shown[0].index) if shown else "NAME"
    lines += [
        "Choose the one wired to the Minitel with --device (its number, or part of its name):",
        f"  mts send {page} --device {example}",
        "Or choose it once in the editor (mts designer): click Audio in the status bar.",
    ]
    return "\n".join(lines)


def _config(args: argparse.Namespace, command: str):
    """The loaded configuration, or None after printing why it could not be loaded."""
    from minitel_studio.config import ConfigError, load_config

    try:
        return load_config(args.config)
    except ConfigError as e:
        print(f"mts {command}: {e}", file=sys.stderr)
        return None


def cmd_config(args: argparse.Namespace) -> int:
    from minitel_studio.config import ConfigError, format_config, load_config

    try:
        config = load_config(args.config)
    except ConfigError as e:
        print(f"mts config: {e}", file=sys.stderr)
        return EXIT_FAILURE
    print(format_config(config), end="")
    return EXIT_OK


def _write_screen(screen, args: argparse.Namespace, output: Path | None) -> None:
    from minitel_studio.emulator.render import render_png, render_text

    if args.text:
        # Sextants and accents need UTF-8. On Windows a redirected stdout otherwise uses the
        # ANSI code page and `mts render page.vdt --text > out.txt` would fail.
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        print(render_text(screen, ansi=args.colour, grey=not args.colour, show_row0=args.row0))
    if output is not None:
        render_png(screen, output, scale=args.scale, grey=not args.colour, show_row0=args.row0)
        print(f"wrote {output}", file=sys.stderr)


class PageError(Exception):
    """A page file that cannot be read or compiled; the message is for the user."""


def page_bytes(path: Path) -> tuple[bytes, list[str]]:
    """The Videotex bytes of a page file and any warnings: a ``.mtp.json`` page is compiled,
    a ``.vdt`` file is used as it is."""
    if path.name.endswith(".mtp.json"):
        from minitel_studio.page.compiler import compile_page
        from minitel_studio.page.io import PageFormatError, load

        try:
            result = compile_page(load(path))
        except OSError as e:
            raise PageError(f"cannot read {path}: {e}") from None
        except PageFormatError as e:
            raise PageError(f"{path}: {e}") from None
        return result.data, [str(w) for w in result.warnings]
    try:
        return path.read_bytes(), []
    except OSError as e:
        raise PageError(f"cannot read {path}: {e}") from None


def cmd_render(args: argparse.Namespace) -> int:
    from minitel_studio.emulator.interpreter import Interpreter

    page: Path = args.page
    try:
        data, warnings = page_bytes(page)
    except PageError as e:
        print(f"mts render: {e}", file=sys.stderr)
        return EXIT_FAILURE
    interpreter = Interpreter()
    interpreter.feed(data)
    for warning in warnings + interpreter.warnings:
        print(f"mts render: {page.name}: {warning}", file=sys.stderr)
    output = args.output
    if output is None and not args.text:
        output = page.parent / (_stem(page) + ".png")
    _write_screen(interpreter.screen, args, output)
    return EXIT_OK


def _stem(path: Path) -> str:
    """The file name without .mtp.json or another suffix."""
    name = path.name
    return name[: -len(".mtp.json")] if name.endswith(".mtp.json") else path.stem


def cmd_compile(args: argparse.Namespace) -> int:
    page: Path = args.page
    if not page.name.endswith(".mtp.json"):
        print("mts compile: give a .mtp.json page", file=sys.stderr)
        return EXIT_USAGE
    try:
        data, warnings = page_bytes(page)
    except PageError as e:
        print(f"mts compile: {e}", file=sys.stderr)
        return EXIT_FAILURE
    output = args.output or page.parent / (_stem(page) + ".vdt")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(data)
    from minitel_studio.page.compiler import BYTES_PER_SECOND_1200

    seconds = len(data) / BYTES_PER_SECOND_1200
    print(f"wrote {output}: {len(data)} bytes, {seconds:.1f} s at 1200 baud", file=sys.stderr)
    for warning in warnings:
        print(f"mts compile: warning: {warning}", file=sys.stderr)
    return EXIT_OK


WAV_TAIL_S = 2.0  # mark carrier after the page in an exported WAV, so the last byte settles


def cmd_wav(args: argparse.Namespace) -> int:
    from minitel_studio.modem.modulator import Modulator
    from minitel_studio.modem.preamble import queue_preamble
    from minitel_studio.modem.wavio import write_wav

    config = _config(args, "wav")
    if config is None:
        return EXIT_FAILURE
    page: Path = args.page
    try:
        data, warnings = page_bytes(page)
    except PageError as e:
        print(f"mts wav: {e}", file=sys.stderr)
        return EXIT_FAILURE
    for warning in warnings:
        print(f"mts wav: warning: {warning}", file=sys.stderr)
    rate = config.audio.sample_rate
    modulator = Modulator(rate, config.audio.output_level_dbfs)
    queue_preamble(modulator, config.modem)
    modulator.queue_bytes(data)
    modulator.queue_mark(WAV_TAIL_S)
    samples = modulator.render_all()
    output = args.output or page.parent / (_stem(page) + ".wav")
    output.parent.mkdir(parents=True, exist_ok=True)
    write_wav(output, samples, rate)
    print(
        f"wrote {output}: {len(data)} bytes of page, {samples.size / rate:.1f} s at {rate} Hz",
        file=sys.stderr,
    )
    return EXIT_OK


def cmd_send(args: argparse.Namespace) -> int:
    from dataclasses import replace

    from minitel_studio.config import CONNECT_WINDOW_S
    from minitel_studio.page.compiler import BYTES_PER_SECOND_1200
    from minitel_studio.settings import Settings
    from minitel_studio.transport.audio_out import Sender, State
    from minitel_studio.transport.devices import AudioUnavailable, NeedsChoice

    config = _config(args, "send")
    if config is None:
        return EXIT_FAILURE
    page: Path = args.page
    try:
        data, warnings = page_bytes(page)
    except PageError as e:
        print(f"mts send: {e}", file=sys.stderr)
        return EXIT_FAILURE
    for warning in warnings:
        print(f"mts send: warning: {warning}", file=sys.stderr)
    audio = config.audio
    if args.device is not None:
        audio = replace(audio, device_out=int(args.device) if args.device.isdigit() else args.device)
    # The same order as the editor: --device, device_out, the device chosen in the editor, the
    # USB card. Otherwise it prints the list and stops: never the system default.
    sender = Sender(audio, config.modem, settings=Settings())
    try:
        # The carrier goes on first; the user presses Connexion/Fin while it plays, because the
        # Minitel drops back to F within about a second without it (PROTOCOL.md §4 [V]).
        ticket = sender.send(data)
        print(f"Output device: {sender.name()}")
        print(f"Page {page.name}: {len(data)} bytes, about "
              f"{len(data) / BYTES_PER_SECOND_1200:.0f} s once connected. Ctrl+C hangs up.")
        print("Carrier on. Press Connexion/Fin on the Minitel now…", end="", flush=True)
        rate = sender.rate
        for left in range(round(CONNECT_WINDOW_S), 0, -1):
            print(f" {left}", end="", flush=True)
            if not sender.wait_sent(round((CONNECT_WINDOW_S - left + 1) * rate)):
                print()
                print("mts send: the audio stream stopped early", file=sys.stderr)
                return EXIT_FAILURE
        print()
        if not sender.wait_sent(sender.preamble_end):
            print("mts send: the audio stream stopped early", file=sys.stderr)
            return EXIT_FAILURE
        print(f"Sending {page.name}…")
        if not sender.wait_sent(ticket):
            print("mts send: the audio stream stopped early", file=sys.stderr)
            return EXIT_FAILURE
        print("Sent.")
        if args.hold:
            print("Holding the carrier so the Minitel stays connected. Ctrl+C hangs up.")
            while sender.state is not State.IDLE:
                time.sleep(0.2)
    except NeedsChoice as e:
        print(f"mts send: {e}", file=sys.stderr)
        try:
            print(device_choices(sender.snapshot(), page), file=sys.stderr)
        except AudioUnavailable:
            pass
        return EXIT_FAILURE
    except AudioUnavailable as e:
        print(f"mts send: {e}", file=sys.stderr)
        return EXIT_FAILURE
    except KeyboardInterrupt:
        print()
        print("Hung up.")
    finally:
        sender.hangup()
    if sender.underflows:
        print(f"Warning: {sender.underflows} audio underflows (gaps in the carrier).")
    return EXIT_OK


def cmd_analyse(args: argparse.Namespace) -> int:
    from minitel_studio.modem.analysis import analyse, format_summary
    from minitel_studio.modem.wavio import WavError, read_wav

    try:
        samples, rate = read_wav(args.wav)
    except (OSError, WavError) as e:
        print(f"mts analyse: {e}", file=sys.stderr)
        return EXIT_FAILURE
    print(format_summary(analyse(samples, rate)), end="")
    return EXIT_OK


def cmd_designer(args: argparse.Namespace) -> int:
    import asyncio
    import logging
    import webbrowser

    from aiohttp import web

    from minitel_studio.designer.server import HOST, Designer, default_pages_dir
    from minitel_studio.settings import Settings
    from minitel_studio.transport.audio_out import Sender

    config = _config(args, "designer")
    if config is None:
        return EXIT_FAILURE
    if args.pages is not None:
        pages = args.pages.expanduser().resolve()
    elif "paths.pages" in config.from_file:
        pages = config.paths.pages
    else:
        pages = default_pages_dir()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)  # the UI polls /api/status
    log = logging.getLogger("minitel_studio.designer")
    version = full_version()
    settings = Settings()
    designer = Designer(pages, Sender(config.audio, config.modem, settings=settings), version)
    url = f"http://{HOST}:{args.port}/"

    async def serve() -> int:
        log.info("Minitel Studio %s", version)
        log.info("Pages folder: %s", pages)
        log.info("Settings file: %s", settings.path)
        runner = web.AppRunner(designer.app(), handle_signals=False)
        await runner.setup()
        try:
            await web.TCPSite(runner, HOST, args.port).start()
        except OSError as e:
            await runner.cleanup()
            print(
                f"mts designer: cannot listen on {url} ({e.strerror or e}).\n"
                "Is Minitel Studio already running? Then use that window, or pick another port:"
                f" mts designer --port {args.port + 1}",
                file=sys.stderr,
            )
            return EXIT_FAILURE
        log.info("Editor: %s  (Safari, Chrome or Edge)", url)
        log.info("Close this window, or press Ctrl+C, to stop Minitel Studio.")
        if not args.no_browser:
            webbrowser.open(url)
        try:
            await asyncio.Event().wait()  # until Ctrl+C or the window closes
        finally:
            await runner.cleanup()
        return EXIT_OK

    try:
        return asyncio.run(serve())
    except KeyboardInterrupt:
        print("Stopped.")
        return EXIT_OK


def cmd_demo(args: argparse.Namespace) -> int:
    from minitel_studio.demo import demo_page, test_card_2
    from minitel_studio.emulator.interpreter import emulate

    data = test_card_2() if args.card == 2 else demo_page()
    if args.vdt is not None:
        args.vdt.parent.mkdir(parents=True, exist_ok=True)
        args.vdt.write_bytes(data)
        print(f"wrote {args.vdt} ({len(data)} bytes)", file=sys.stderr)
    _write_screen(emulate(data), args, args.output)
    return EXIT_OK


def _add_view_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--colour", action="store_true", help="draw in colour instead of Minitel 1 greys")
    p.add_argument("--text", action="store_true", help="also print the screen as text")
    p.add_argument("--scale", type=int, default=2, help="pixels per screen pixel (default: 2)")
    p.add_argument("--row0", action="store_true", help="include the status row (row 0)")


# --- stubs ----------------------------------------------------------------------------------


def _stub(name: str, phase: int) -> Handler:
    def handler(args: argparse.Namespace) -> int:
        print(f"mts {name}: not implemented yet (phase {phase})", file=sys.stderr)
        return EXIT_FAILURE

    handler.phase = phase  # type: ignore[attr-defined]  # read by the tests
    return handler


# --- parser ---------------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mts",
        description="Minitel Studio: page designer and programmable server for a real Minitel 1.",
        epilog="Docs: README.md and docs/ in the repository. Run 'mts COMMAND --help' for details.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {full_version()}")
    parser.add_argument(
        "--config",
        type=Path,
        metavar="PATH",
        help="config file to use (default: ./minitel.toml if it exists, else built-in defaults)",
    )
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")

    def add(name: str, handler: Handler, help: str) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=help, description=help)
        p.set_defaults(handler=handler)
        return p

    # Phase 0
    add("devices", cmd_devices, "list audio devices and host APIs")
    add("config", cmd_config, "show the effective configuration and where it was loaded from")

    # Phase 2: modem and WAV
    p = add("wav", cmd_wav, "page (.mtp.json or .vdt) to WAV, with the answer preamble")
    p.add_argument("page", type=Path, help="page file (.mtp.json or .vdt)")
    p.add_argument(
        "-o", "--output", type=Path, metavar="WAV", help="output WAV (default: next to the page)"
    )
    p = add("send", cmd_send, "send a page to the Minitel through the sound card")
    p.add_argument("page", type=Path, help="page file (.mtp.json or .vdt)")
    p.add_argument(
        "--hold", action="store_true", help="keep the carrier on after the page until Ctrl+C"
    )
    p.add_argument(
        "--device", metavar="NAME|INDEX",
        help="output device (index, or part of its name, from 'mts devices'); default: "
             "device_out, else the one chosen in the editor, else a USB PnP Sound Device. "
             "Never the system default",
    )
    p = add("decode", _stub("decode", 2), "demodulate a recording; dump bytes and parsed events")
    p.add_argument("wav", type=Path, help="input WAV recording")
    p.add_argument("--baud", type=int, choices=(1200, 75), help="channel to decode")
    p = add("analyse", cmd_analyse, "summarise tones, durations and levels in a recording")
    p.add_argument("wav", type=Path, help="input WAV recording")

    # Phase 3: live audio link
    add("term", _stub("term", 3), "interactive raw terminal to the Minitel over audio")
    add("probe", _stub("probe", 3), "answer, send capability test pages, ask ENQROM, log results")

    # Emulator
    p = add("render", cmd_render, "screenshot a page through the emulator (PNG or text)")
    p.add_argument("page", type=Path, help="page file (.mtp.json or .vdt)")
    p.add_argument(
        "-o", "--output", type=Path, metavar="PNG", help="output PNG (default: next to the page)"
    )
    _add_view_options(p)
    p = add("demo", cmd_demo, "build the showcase page (test card 1) or test card 2 and render it")
    p.add_argument(
        "--card", type=int, choices=(1, 2), default=1,
        help="1: the showcase (the designer's test card); 2: test card 2 (default: 1)",
    )
    p.add_argument(
        "-o", "--output", type=Path, metavar="PNG", default=Path("out/demo.png"),
        help="output PNG (default: out/demo.png)",
    )
    p.add_argument("--vdt", type=Path, metavar="VDT", help="also save the page's Videotex bytes")
    _add_view_options(p)

    # Phase 4: page model and compiler
    p = add("compile", cmd_compile, "compile a page to .vdt, with size and warnings")
    p.add_argument("page", type=Path, help="page file (.mtp.json)")
    p.add_argument(
        "-o", "--output", type=Path, metavar="VDT", help="output .vdt (default: next to the page)"
    )
    p = add("import-vdt", _stub("import-vdt", 4), "convert a .vdt into an editable .mtp.json page")
    p.add_argument("vdt", type=Path, help="input .vdt file")
    p.add_argument("-o", "--output", type=Path, metavar="MTP", help="output .mtp.json file")

    # Phase 5: server framework
    p = add("serve", _stub("serve", 5), "run a service")
    p.add_argument("service", type=Path, help="service script (.py)")
    p.add_argument(
        "--transport",
        choices=("audio", "ws", "tcp", "loopback"),
        default="audio",
        help="how to reach the Minitel (default: audio)",
    )
    p = add("virtual", _stub("virtual", 5), "open the virtual Minitel in the browser")
    p.add_argument("service", type=Path, nargs="?", help="service script (.py) to run")

    # Phase 6: designer
    p = add("designer", cmd_designer, "open the page editor in the browser")
    p.add_argument(
        "--pages", type=Path, metavar="DIR",
        help="pages folder (default: [paths] pages in minitel.toml if set, "
        "else Documents/Minitel Studio/pages)",
    )
    p.add_argument("--port", type=int, default=8370, help="HTTP port (default: 8370)")
    p.add_argument("--no-browser", action="store_true", help="do not open a browser window")

    return parser


def _safe_console() -> None:
    """Never crash on printing: device names and paths can hold characters the console's
    encoding lacks (e.g. a cp1252 pipe on Windows). Replace them instead."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="replace")


def main(argv: Sequence[str] | None = None) -> int:
    _safe_console()
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return EXIT_USAGE
    return args.handler(args)


if __name__ == "__main__":
    sys.exit(main())
