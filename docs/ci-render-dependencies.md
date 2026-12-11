# Hosted Ubuntu render dependencies

The render, MIDI, GPU and Pages jobs use
[`scripts/install_ci_render_dependencies.sh`](../scripts/install_ci_render_dependencies.sh).
On Ubuntu 24.04 amd64 it uses the runner's mirror first. If index refresh or
package download fails, it retries with a temporary source list pointing to
the official signed Ubuntu archive and security archive. The fallback does
not replace system source configuration or relax signature verification.

The log distinguishes index refresh, package download and package
configuration, and prints the command exit status. The script downloads
the package set before invoking dpkg, so mirror fallback does not retry
an interrupted package configuration. Headless MIDI installs JACK without
optional desktop recommendations. The actual renderer, native JACK
qualification and Pages deployment checks are unchanged.
