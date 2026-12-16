"""Notify about public WikiVibe Linux releases. Never download or run an installer."""

import json
import re
import threading
import urllib.request
from http.client import HTTPException
from pathlib import Path

from i18n import tr

_REPO = "wikivibe-dev/wikivibe-desktop"
_API = f"https://api.github.com/repos/{_REPO}/releases"
_TAG = f"https://github.com/{_REPO}/releases/tag/linux-v"
_VERSION = re.compile(r"([0-9]+)\.([0-9]+)\.([0-9]+)(?:-preview\.([0-9]+))?")
_PAGE_SIZE = 100
_MAX_PAGES = 10
_MAX_BYTES = 4 * 1024 * 1024


def version_key(version):
    """The Linux workflow publishes X.Y.Z-preview.N and X.Y.Z (after all previews)."""
    if not isinstance(version, str) or len(version) > 64:
        return None
    match = _VERSION.fullmatch(version)
    if not match:
        return None
    major, minor, patch, preview = match.groups()
    return int(major), int(minor), int(patch), preview is None, int(preview or 0)


def installed_version():
    try:
        debian = Path(__file__).with_name("version").read_text(encoding="ascii").strip()
    except (OSError, UnicodeError):
        return None
    version = debian.replace("~", "-", 1)
    return version if version_key(version) is not None else None


def latest_linux_release():
    # /latest excludes previews and the newest release in this repo may be for macOS.
    best = best_key = None
    for page in range(1, _MAX_PAGES + 1):
        request = urllib.request.Request(
            f"{_API}?per_page={_PAGE_SIZE}&page={page}",
            headers={"Accept": "application/vnd.github+json", "User-Agent": "WikiVibe-Linux"},
        )
        with urllib.request.urlopen(request, timeout=10) as response:
            data = response.read(_MAX_BYTES + 1)
            if len(data) > _MAX_BYTES:
                raise ValueError("Oversized release list")
            releases = json.loads(data)
            if not isinstance(releases, list):
                raise ValueError("Invalid release list")
            # Never follow arbitrary URLs from the response, even for pagination.
            links = response.headers.get("Link")
            more = 'rel="next"' in links if links else len(releases) == _PAGE_SIZE
        for release in releases:
            if not isinstance(release, dict) or release.get("draft"):
                continue
            tag = release.get("tag_name")
            if not isinstance(tag, str) or not tag.startswith("linux-v"):
                continue
            version = tag.removeprefix("linux-v")
            key = version_key(version)
            if key is not None and (best_key is None or key > best_key):
                best, best_key = version, key
        if not more:
            return best
    raise ValueError("Incomplete release list")


def install(desktop, header):
    """Attach an independent update check to the GTK 3 account window."""
    from gi.repository import Gio, GLib, Gtk

    menu = Gtk.MenuButton()
    menu.set_label(tr("Updates"))
    header.pack_start(menu)
    popover = Gtk.Popover.new(menu)
    menu.set_popover(popover)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=12)
    popover.add(box)
    current = installed_version()
    if current is None:
        box.add(Gtk.Label(label=tr("Installed version unavailable.")))
        box.show_all()
        return

    box.add(Gtk.Label(label=tr("Installed: {version}", version=current), xalign=0))
    status = Gtk.Label(xalign=0)
    status.set_line_wrap(True)
    status.set_max_width_chars(40)
    box.add(status)
    link = Gtk.LinkButton.new_with_label(_TAG + current, tr("View release on GitHub"))
    link.set_no_show_all(True)
    box.add(link)
    button = Gtk.Button.new_with_label(tr("Check for updates"))
    box.add(button)
    box.show_all()
    last_update = None

    def finished(latest, failed, automatic):
        nonlocal last_update
        button.set_sensitive(True)
        if failed:
            status.set_text(tr("Could not check for updates. Try again later."))
            return
        if latest is None or version_key(latest) <= version_key(current):
            status.set_text(tr("No Linux releases found.") if latest is None else tr("WikiVibe is up to date."))
            link.hide()
            menu.get_style_context().remove_class("suggested-action")
            return
        message = tr("WikiVibe {version} is available for Linux.", version=latest)
        status.set_text(message)
        link.set_uri(_TAG + latest)
        link.show()
        menu.get_style_context().add_class("suggested-action")
        if automatic and latest != last_update:
            notification = Gio.Notification.new("WikiVibe")
            notification.set_body(message)
            desktop.send_notification("linux-update", notification)
        last_update = latest

    def worker(automatic):
        try:
            latest = latest_linux_release()
        except (OSError, HTTPException, ValueError, RecursionError):
            GLib.idle_add(finished, None, True, automatic)
        else:
            GLib.idle_add(finished, latest, False, automatic)

    def check(automatic):
        # Do not compete with session restore for Desktop.start's account busy flag.
        if button.get_sensitive():
            button.set_sensitive(False)
            status.set_text(tr("Checking for updates..."))
            threading.Thread(target=worker, args=(automatic,), daemon=True).start()
        return GLib.SOURCE_CONTINUE

    button.connect("clicked", lambda _: check(False))
    if desktop.home == Path.home():
        check(True)
        GLib.timeout_add_seconds(24 * 60 * 60, check, True)
