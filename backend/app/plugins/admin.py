"""Compatibility helpers for the former, separate plugin administrator gate.

Plugin routes use the application's access-token and CSRF guards. Keep these
helpers for installed plugins and older host integrations; a second token is
no longer required, including through LAN connections and reverse proxies.
"""


def is_admin():
    return True


def require_admin():
    return None
