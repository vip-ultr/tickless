"""Patch the bgutil yt-dlp POT plugin for the pinned yt-dlp/server combo.

Two incompatibilities between plugin 1.3.1, the yt-dlp nightly in this image,
and server v0.8.1 (the latest server release):

1. Base URL: yt-dlp's ``configuration_arg`` can hand back a plain string (or a
   list of its characters) where the plugin expects a one-element list.
   Indexing that yields "h" for "http://...", so the provider pings "h/ping",
   never gets a token, and YouTube downloads 403.

2. Major version check: the plugin refuses to run when the server's major
   version differs (server is 0.8.1, plugin is 1.3.1). The API is compatible
   with the pinned server, so the check is relaxed to a warning.

Run after installing ``bgutil-ytdlp-pot-provider==1.3.1`` (see Dockerfile).
Idempotent; fails the build if the plugin layout changes so this can't be
silently skipped.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

BASE_URL_OLD = """    @functools.cached_property
    def _base_url(self):
        base_url = self._configuration_arg('base_url', default=[None])[0]

        if base_url:
            return base_url

        # check deprecated arg
        deprecated_base_url = self.ie._configuration_arg(
            ie_key='youtube', key='getpot_bgutil_baseurl', default=[None])[0]
"""

BASE_URL_NEW = """    @functools.cached_property
    def _base_url(self):
        base_url = _first_setting(self._configuration_arg('base_url', default=[None]))

        if base_url:
            return base_url

        # check deprecated arg
        deprecated_base_url = _first_setting(self.ie._configuration_arg(
            ie_key='youtube', key='getpot_bgutil_baseurl', default=[None]))
"""

VERSION_OLD = """        if not got_version or _major(got_version) != _major(self.PROVIDER_VERSION):
            self._warn_and_raise(
                f'Plugin and {name} major versions are mismatched. '
                f'Update both the plugin and the {name} to the same version to proceed.')
"""

VERSION_NEW = """        if not got_version:
            self._warn_and_raise(
                f'Plugin and {name} versions are incompatible (server reported no version).')
        if _major(got_version) != _major(self.PROVIDER_VERSION):
            # The pinned server (0.8.1) is the latest release and its API is
            # compatible with this plugin; continue instead of refusing.
            self.logger.warning(
                f'Plugin and {name} major versions differ '
                f'(plugin: {self.PROVIDER_VERSION}, {name}: {got_version}); continuing.')
"""

HELPER_MARKER = "from yt_dlp_plugins.extractor.getpot_bgutil import BgUtilPTPBase\n"
HELPER = '''
def _first_setting(value):
    """Return a configured value from yt-dlp's list-style setting helper.

    Some yt-dlp builds pass a plain string (or a list of its characters) where
    the plugin expects a one-element list. Indexing that directly would return
    the URL's first character ("h" for "http://..."), so normalize both.
    """
    if isinstance(value, str):
        return value
    if isinstance(value, (list, tuple)):
        if not value:
            return None
        if len(value) == 1:
            return value[0]
        if all(isinstance(part, str) and len(part) == 1 for part in value):
            return "".join(value)
        return value[0]
    return value


'''


def main() -> int:
    http_spec = importlib.util.find_spec("yt_dlp_plugins.extractor.getpot_bgutil_http")
    base_spec = importlib.util.find_spec("yt_dlp_plugins.extractor.getpot_bgutil")
    if http_spec is None or not http_spec.origin:
        print("patch_pot_plugin: plugin not found", file=sys.stderr)
        return 1
    http_path = Path(http_spec.origin)
    base_path = Path(base_spec.origin) if base_spec and base_spec.origin else http_path

    changed = False

    http_text = http_path.read_text()
    if "_first_setting" not in http_text:
        if BASE_URL_OLD not in http_text:
            print(f"patch_pot_plugin: unsupported base-url block in {http_path}", file=sys.stderr)
            return 1
        http_path.write_text(
            http_text.replace(BASE_URL_OLD, BASE_URL_NEW, 1).replace(
                HELPER_MARKER, HELPER_MARKER + HELPER, 1
            )
        )
        print(f"patch_pot_plugin: patched base URL ({http_path})")
        changed = True

    base_text = base_path.read_text()
    if "major versions differ" not in base_text:
        if VERSION_OLD not in base_text:
            print(f"patch_pot_plugin: unsupported version block in {base_path}", file=sys.stderr)
            return 1
        base_path.write_text(base_text.replace(VERSION_OLD, VERSION_NEW, 1))
        print(f"patch_pot_plugin: patched version check ({base_path})")
        changed = True

    if not changed:
        print("patch_pot_plugin: already patched")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())