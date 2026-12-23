"""Kept for the released Video plugins, which ask here whether a Live session is open.

LDS no longer has a Live plugin, so the answer is always no.
"""


def session():
    return None


__all__ = ['session']
