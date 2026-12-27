# Changelog

## 0.2.1 - 2026-12-26

- Fix every request to a foreign site taking about 5 extra seconds in rule mode with TUN on, on networks that
  can't reach 1.1.1.1 / 8.8.8.8 directly (such as mainland China): these DNS servers are now queried both
  directly and through the current node, and the first answer wins. In direct mode, too, these DNS queries are
  also sent through the current node; they are encrypted (DoH). Domestic sites missing from the built-in domain
  list now go direct when DNS returns a mainland China IP. Those that give visitors abroad an overseas CDN address
  still use the proxy, as before.
- With TUN on, UDP to foreign domains now works in global mode and through fixed node ports on such networks
  (if the node supports UDP); it used to fail because the domain could not be resolved.
- If you use TUN, run `mihomo-cli doctor --fix` after upgrading, so the core loads the new DNS settings. Until
  then `doctor` may report the config as out of date and fixed node ports as taken. If foreign sites are still
  slow afterwards (this happens when you switched modes between upgrading and running it), also run
  `mihomo-cli service restart`. Disconnect any other VPN that has its own TUN device first and reconnect it
  after the restart: TUN is suspended when the service starts while such a device exists.

## 0.2.0 - 2026-11-04

- Fixed node ports: `mihomo-cli port add <port> <link>` opens an extra local port (127.0.0.1, HTTP and
  SOCKS5, UDP included) whose traffic always uses that one node, whatever node or mode is selected. If the
  node can't be used the port refuses connections rather than going direct. `port add --file <file> --start
  <port>` imports one link per line onto consecutive ports, `port list [--ip]` shows each port's node,
  listening state and exit IP, and `port rm` removes ports. Also in the menu. Needs core v1.19.27 or newer;
  `install` and `core upgrade` refuse older versions while fixed node ports are set.
- `status` shows one line for fixed node ports; `doctor` adds check D16 (ports listening, nodes loaded,
  core version). `backup restore` restores fixed node ports too; restoring a backup made by an older
  version removes the current ones, with a warning.

## 0.1.3 - 2026-10-29

- Fix system DNS sometimes not being taken over after boot when TUN is on: the service could start before
  WiFi had a default route, the DNS step failed once with `no default route interface` and was never retried.
  It now waits up to 25 seconds for the default route, checks the interface DNS again 2 seconds after taking
  over and re-applies it once if NetworkManager has reset it. If the network never comes up, the log line says
  so and `doctor` D13 tells you to run `mihomo-cli doctor --fix` once the network is up.
- When sudo needs a password but there is no terminal (for example a command run directly over ssh), the
  error now says so and suggests `ssh -t` or running `sudo -v` first. A failed `doctor --fix` for D13 points to
  the `[tun]` output above it instead of claiming TUN was turned off.

## 0.1.2 - 2026-10-21

- Fix the interactive menu crashing on Python 3.8 (Ubuntu 20.04) with `AttributeError: 'VSplit' object has no
  attribute 'content'`: questionary 2.1.0, the last release for Python 3.8, does not work with prompt_toolkit
  3.0.52 or later, so prompt_toolkit is now kept below 3.0.52 on Python 3.8. Reinstall or upgrade to pick it up.
- README: badges, a three-line usage example and a terminal demo animation; `scripts/make-assets.py`
  regenerates the demo GIF and the social preview image from a real session against a fake core.
- README: How it works, Prerequisites, Supported platforms and FAQ sections, plus a platform badge.
- CONTRIBUTING.md and SECURITY.md; links in `README.md` are full URLs so they work on the PyPI
  project page, and CI checks this.

## 0.1.1 - 2026-10-21

- Fix `node test <name>` reporting "no such node" and `doctor` D09 failing: single-node latency now uses the
  provider healthcheck endpoint, since all nodes live in providers.
- `install` / `uninstall` ask for the sudo password up front, so typing it slowly no longer hits the
  15-second timeout of the first service command.
- README: how to install `pipx` on Ubuntu first.

## 0.1.0 - 2026-10-21

- First release: Linux (Ubuntu 20.04 / 22.04 / 24.04) command-line client built on the mihomo core.
- Interactive menu and direct commands; proxy services (subscription / local file / manual nodes),
  node switching, latency test and `node auto`, global / rule / direct modes, CN-sites switch.
- systemd service installed with a single sudo; TUN mode with systemd-resolved DNS takeover.
- Automatic backup before every change with rollback on failure; `backup restore`.
- `doctor` with 15 checks and `--fix`; `--json` output; English / Chinese help; shell completion.
