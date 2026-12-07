#!/bin/bash
# Minitel Studio: one-command install for macOS. Paste into Terminal:
#
#   curl -fsSL https://raw.githubusercontent.com/esidegallery/minitel-studio/main/install/mac/install.sh | bash
#
# It needs no administrator password, no Xcode, no Homebrew and no git. It:
#   1. installs uv (a small Python manager from Astral) for this user, if it is missing;
#   2. creates ~/MinitelStudio and puts the launcher there (run.sh);
#   3. puts "Minitel Studio" on the Desktop: double-click it to start;
#   4. starts Minitel Studio once.
# To uninstall: delete ~/MinitelStudio, ~/.local/bin/uv and the Desktop icon. Your pages stay in
# Documents/Minitel Studio.
#
# For testing a branch: ... | MTS_BRANCH=some-branch bash   (the launcher then follows it).
# MTS_NO_BROWSER=1 starts without opening the browser (CI). MTS_NO_RUN=1 installs only.
# MTS_REF fetches the launcher from that commit instead of the branch (CI: raw GitHub URLs for
# a branch can be a few minutes stale after a push).

# Everything is inside main(), which runs on the last line: with "curl | bash", bash reads this
# script from the pipe, so nothing runs until the whole script has arrived.
main() {
  set -eu
  local repo="esidegallery/minitel-studio"
  local branch="${MTS_BRANCH:-main}"
  local ref="${MTS_REF:-$branch}"
  local home="$HOME/MinitelStudio"
  local launcher="$HOME/Desktop/Minitel Studio.command"

  echo "Installing Minitel Studio"
  echo "-------------------------"
  if [ "$(uname -s)" != "Darwin" ]; then
    echo "This installer is for macOS. On Windows, see the README."
    exit 1
  fi

  if [ -x "$HOME/.local/bin/uv" ] || [ -x "$HOME/.cargo/bin/uv" ] || command -v uv >/dev/null 2>&1; then
    echo "uv is already installed."
  else
    echo "Installing uv (it downloads Python for Minitel Studio)..."
    # UV_NO_MODIFY_PATH: leave the shell's startup files alone; the launcher knows where uv is.
    curl -LsSf https://astral.sh/uv/install.sh | env UV_NO_MODIFY_PATH=1 sh
  fi

  mkdir -p "$home"
  if [ "$branch" != "main" ]; then
    echo "$branch" > "$home/branch"
  else
    rm -f "$home/branch"
  fi
  echo "Downloading the launcher ($ref)..."
  curl -fsSL -o "$home/run.sh.new" "https://raw.githubusercontent.com/$repo/$ref/install/mac/run.sh"
  chmod +x "$home/run.sh.new"
  mv -f "$home/run.sh.new" "$home/run.sh"

  mkdir -p "$HOME/Desktop"
  cat > "$launcher" <<'EOF'
#!/bin/bash
# Double-click to start Minitel Studio. Close this window to stop it.
exec "$HOME/MinitelStudio/run.sh"
EOF
  chmod +x "$launcher"
  echo "Added \"Minitel Studio\" to the Desktop."

  if [ -n "${MTS_NO_RUN:-}" ]; then
    echo "Installed. Double-click \"Minitel Studio\" on the Desktop to start."
    return 0
  fi
  echo
  echo "Starting Minitel Studio. Next time, double-click \"Minitel Studio\" on the Desktop."
  echo
  exec "$home/run.sh" </dev/null
}

main "$@"
