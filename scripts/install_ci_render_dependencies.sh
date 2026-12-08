#!/usr/bin/env bash
set -euo pipefail

install_render_dependencies() (
  local os="$1" suite="$2" architecture="$3"
  shift 3
  local -a packages=(ffmpeg fonts-dejavu-core)
  local -a install_options=() source_options=()
  case "${1:-}" in
    --gpu) packages+=(libgl1-mesa-dev libgl1-mesa-dri libegl1 libglfw3 xvfb xauth ninja-build) ;;
    --midi)
      packages+=(jackd2)
      # Dummy JACK does not need qjackctl, FireWire tools, or a desktop.
      install_options+=(--no-install-recommends)
      ;;
    '') ;;
    *) echo "usage: $0 [--gpu|--midi]" >&2; exit 2 ;;
  esac
  if [[ $# -gt 1 || ( $# -eq 1 && -z "$1" ) ]]; then
    echo "usage: $0 [--gpu|--midi]" >&2
    exit 2
  fi

  local fallback_dir="" route="runner mirror" attempt result started="$SECONDS"
  trap 'if [[ -n "$fallback_dir" ]]; then rm -f -- "$fallback_dir/ubuntu.list"; rmdir -- "$fallback_dir"; fi' EXIT

  # FFmpeg is in universe, which some Ubuntu runner images omit.
  if [[ "$os" == ubuntu ]]; then
    sudo timeout --signal=TERM --kill-after=15s 120s add-apt-repository --yes --no-update universe
  fi

  # Finish acquiring packages before invoking dpkg. A slow mirror can then be
  # abandoned without interrupting package configuration or changing sources
  # for later steps on the runner.
  for attempt in 1 2 3; do
    if [[ $attempt -eq 2 && "$os" == ubuntu && "$suite" == noble && "$architecture" == amd64 ]]; then
      fallback_dir=$(mktemp -d "${RUNNER_TEMP:-${TMPDIR:-/tmp}}/fr-apt.XXXXXX")
      cat > "$fallback_dir/ubuntu.list" <<'APT'
deb [signed-by=/usr/share/keyrings/ubuntu-archive-keyring.gpg] https://archive.ubuntu.com/ubuntu/ noble main restricted universe multiverse
deb [signed-by=/usr/share/keyrings/ubuntu-archive-keyring.gpg] https://archive.ubuntu.com/ubuntu/ noble-updates main restricted universe multiverse
deb [signed-by=/usr/share/keyrings/ubuntu-archive-keyring.gpg] https://security.ubuntu.com/ubuntu/ noble-security main restricted universe multiverse
APT
      source_options=(-o "Dir::Etc::sourcelist=$fallback_dir/ubuntu.list" -o Dir::Etc::sourceparts=- -o APT::Get::List-Cleanup=false)
      route="signed Ubuntu archive fallback"
    fi

    echo "Fetching CI render dependencies (attempt $attempt/3: $route)"
    if sudo timeout --signal=TERM --kill-after=15s 180s env DEBIAN_FRONTEND=noninteractive \
      apt-get "${source_options[@]}" -o Acquire::Retries=1 -o APT::Update::Error-Mode=any update -qq; then
      if sudo timeout --signal=TERM --kill-after=15s 240s env DEBIAN_FRONTEND=noninteractive \
        apt-get "${source_options[@]}" -o Acquire::Retries=1 install -y --download-only "${install_options[@]}" "${packages[@]}"; then
        if sudo timeout --signal=TERM --kill-after=15s 600s env DEBIAN_FRONTEND=noninteractive \
          apt-get "${source_options[@]}" install -y --no-download "${install_options[@]}" "${packages[@]}"; then
          echo "CI render dependencies installed via $route in $((SECONDS - started))s"
          exit 0
        else
          result=$?
          echo "CI render dependency configuration failed (exit $result); not retrying dpkg" >&2
          exit "$result"
        fi
      else
        result=$?
        echo "CI render dependency download failed via $route (exit $result)" >&2
      fi
    else
      result=$?
      echo "CI render dependency index update failed via $route (exit $result)" >&2
    fi
    if [[ $attempt -lt 3 ]]; then
      sleep $((attempt * 10))
    fi
  done

  echo "Unable to fetch CI render dependencies after three bounded attempts" >&2
  exit 1
)

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  if [[ -r /etc/os-release ]]; then
    . /etc/os-release
  fi
  install_render_dependencies "${ID:-}" "${VERSION_CODENAME:-}" "$(dpkg --print-architecture)" "$@"
fi
