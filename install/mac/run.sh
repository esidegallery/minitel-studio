#!/bin/bash
# Minitel Studio launcher for macOS. install.sh copies this to ~/MinitelStudio/run.sh, and the
# desktop "Minitel Studio.command" runs it.
#
# Every start:
#   1. download the latest app from GitHub as a zip (no git needed) into ~/MinitelStudio/app,
#      replacing the old copy only once the new one is complete;
#   2. write app/VERSION (the commit), which the app shows as its version;
#   3. run the editor with uv (uv fetches Python 3.14 and the packages the first time).
# Offline, it uses the copy it already has. Closing the Terminal window stops the app.
#
# Settings (environment variables, for testing): MTS_BRANCH (default: the branch install.sh was
# given, else main), MTS_NO_BROWSER=1 (do not open the browser), MTS_NO_UPDATE=1.

set -u

REPO="esidegallery/minitel-studio"
MTS_HOME="$HOME/MinitelStudio"
APP="$MTS_HOME/app"
BRANCH="${MTS_BRANCH:-$(cat "$MTS_HOME/branch" 2>/dev/null || echo main)}"
# uv keeps the app's Python environment outside app/, so updates do not throw it away.
export UV_PROJECT_ENVIRONMENT="$MTS_HOME/venv"

say() { printf '%s  %s\n' "$(date +%H:%M:%S)" "$*"; }

find_uv() {
  if [ -x "$HOME/.local/bin/uv" ]; then echo "$HOME/.local/bin/uv"; return; fi
  if [ -x "$HOME/.cargo/bin/uv" ]; then echo "$HOME/.cargo/bin/uv"; return; fi
  command -v uv 2>/dev/null
}

is_sha() { [[ "$1" =~ ^[0-9a-f]{40}$ ]]; }

# Download one branch into $APP. Returns non-zero (and leaves $APP alone) on any failure.
update() {
  local branch="$1" tmp dir sha api_sha
  tmp="$(mktemp -d "$MTS_HOME/.download.XXXXXX")" || return 1
  if ! curl -fsSL --connect-timeout 10 --max-time 300 -o "$tmp/app.zip" \
      "https://github.com/$REPO/archive/refs/heads/$branch.zip"; then
    rm -rf "$tmp"; return 1
  fi
  if ! unzip -q "$tmp/app.zip" -d "$tmp/unzipped"; then
    rm -rf "$tmp"; return 1
  fi
  dir="$(find "$tmp/unzipped" -mindepth 1 -maxdepth 1 -type d | head -n 1)"
  if [ -z "$dir" ] || [ ! -f "$dir/pyproject.toml" ]; then
    rm -rf "$tmp"; return 1
  fi
  # The commit: from the GitHub API, checked against the zip's own comment (GitHub stores the
  # commit there), which wins if a push landed between the two downloads.
  api_sha="$(curl -fsSL --connect-timeout 10 --max-time 30 \
    -H 'Accept: application/vnd.github.sha' \
    "https://api.github.com/repos/$REPO/commits/$branch" 2>/dev/null || true)"
  sha="$(unzip -z "$tmp/app.zip" 2>/dev/null | tail -n 1 | tr -d '[:space:]')"
  is_sha "$sha" || sha="$api_sha"
  if is_sha "$sha"; then echo "$sha" > "$dir/VERSION"; fi
  rm -rf "$APP.old"
  if [ -d "$APP" ]; then mv "$APP" "$APP.old" || { rm -rf "$tmp"; return 1; }; fi
  if ! mv "$dir" "$APP"; then
    [ -d "$APP.old" ] && mv "$APP.old" "$APP"
    rm -rf "$tmp"; return 1
  fi
  rm -rf "$APP.old" "$tmp"
  # Keep this launcher up to date too. mv swaps the file without touching the copy bash is
  # reading now.
  if [ -f "$APP/install/mac/run.sh" ]; then
    cp "$APP/install/mac/run.sh" "$MTS_HOME/run.sh.new" && chmod +x "$MTS_HOME/run.sh.new" \
      && mv -f "$MTS_HOME/run.sh.new" "$MTS_HOME/run.sh"
  fi
  return 0
}

main() {
  echo "Minitel Studio"
  echo "--------------"
  mkdir -p "$MTS_HOME"
  local uv offline=""
  uv="$(find_uv)"
  if [ -z "$uv" ]; then
    echo "uv is missing. Run the install command again (see docs/MAC-SETUP.md)."
    exit 1
  fi

  if [ -n "${MTS_NO_UPDATE:-}" ]; then
    say "Not checking for updates (MTS_NO_UPDATE is set)."
  else
    say "Checking for updates ($BRANCH)..."
    if update "$BRANCH"; then
      say "Up to date: $(cut -c1-7 "$APP/VERSION" 2>/dev/null || echo unknown)"
    elif [ "$BRANCH" != "main" ] && update main; then
      # The test branch is gone (merged): follow main from now on.
      echo main > "$MTS_HOME/branch"
      say "Branch $BRANCH is gone; switched to main: $(cut -c1-7 "$APP/VERSION" 2>/dev/null)"
    elif [ -d "$APP" ]; then
      offline="--offline"
      say "No connection to GitHub: using the copy already here."
    else
      echo
      echo "Could not download Minitel Studio, and there is no copy yet."
      echo "Check the internet connection, then double-click Minitel Studio again."
      exit 1
    fi
  fi

  local args=(designer)
  [ -n "${MTS_NO_BROWSER:-}" ] && args+=(--no-browser)
  say "Starting (the first start downloads Python and takes a minute or two)..."
  cd "$MTS_HOME" || exit 1
  # shellcheck disable=SC2086 # $offline is empty or one flag
  exec "$uv" run $offline --python 3.14 --project "$APP" mts "${args[@]}"
}

main "$@"
