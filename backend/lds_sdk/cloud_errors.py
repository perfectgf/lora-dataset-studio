"""Shared exception identities for the versioned Cloud product contract."""


class LivePodError(RuntimeError):
    """A refused or failed rental of a cloud render session."""


class VastError(RuntimeError):
    """A sanitized provider API failure."""


__all__ = ['LivePodError', 'VastError']
