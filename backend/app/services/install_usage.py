"""Opt-in receipts for what Setup installs, and why an installation, an LDS update or a
plugin change stopped.

Closed names only. An action id, a package, a file, an address, a plugin name or a line
of the install log is read here to choose one of those names, and never sent.
"""
import errno
import re
import socket
import urllib.error
import zipfile

import requests

from ..usage_statistics import (ERROR_REASONS, finish_operation, operation_context,
                                operation_ticket, reason_code)

_KINDS = {'aitoolkit_install': 'install_trainer', 'ollama_runtime': 'install_vision_engine',
          'ollama_model': 'install_vision_model'}
_DISK_FULL = {errno.ENOSPC, getattr(errno, 'EDQUOT', errno.ENOSPC)}

# What pip, git, Ollama, huggingface_hub and LDS's own downloaders write when they stop.
# Most telling first: a pip without a network also ends on "No matching distribution".
_LOG_CAUSES = tuple((reason, re.compile(pattern, re.IGNORECASE)) for reason, pattern in (
    ('low_disk_space', r'no space left on device|errno 28\b|winerror (?:39|112)\b'
                       r'|not enough (?:disk |free )?space'),
    ('access_denied', r'\bhttp 40[13]\b|\b40[13] client error|gatedrepoerror'),
    ('vision_engine_stopped', r'could not reach ollama'),
    ('network_unavailable', r'network error:|retry\(total=0\b|max retries exceeded'
                            r'|could not resolve host|failed to connect to|no such host|dial tcp'
                            r'|localentrynotfounderror|connect(?:ion)?error|(?:connect|read)timeout'
                            r'|read timed out|connection (?:aborted|reset)|incompleteread'
                            r'|stopped sending progress|closed the pull stream'),
    ('package_unavailable', r'no matching distribution|could not find a version that satisfies'
                            r'|resolutionimpossible|conflicting dependencies|failed building wheel'
                            r'|failed to build|metadata-generation-failed|subprocess-exited-with-error'),
    ('file_locked', r'winerror (?:5|32|33)\b|errno 13\b|permission denied'
                    r'|being used by another process'),
    ('download_refused', r'\bhttp [45]\d\d\b|\b[45]\d\d (?:client|server) error'
                         r'|checksum did not match|download verification failed'
                         r'|not usable weights|unexpected (?:http redirect|zip layout)'),
    ('python_missing', r'could not prepare the managed python'),
    ('check_failed', r'not load in this environment|missing module:|post-install check failed'
                     r'|do not import in the new environment|half installed|verification (?:did not finish|import|interpreter)'
                     r'|pinned model file is missing'),
))
# A step that ended well, or an attempt LDS retries: what came before is not the cause.
_SETTLED = re.compile(r'successfully installed|transient file-lock error', re.IGNORECASE)


def _type_cause(exc):
    status = exc.code if isinstance(exc, urllib.error.HTTPError) else (
        getattr(exc, 'status_code', None)
        or getattr(getattr(exc, 'response', None), 'status_code', None))
    if type(status) is int and status >= 400:
        return 'access_denied' if status in (401, 403) else 'download_refused'
    # The network errors of requests are also OSErrors: ask for them before the disk.
    if isinstance(exc, (requests.RequestException, urllib.error.URLError, socket.gaierror,
                        ConnectionError, TimeoutError)):
        return 'network_unavailable'
    if isinstance(exc, OSError):
        code = getattr(exc, 'winerror', None)
        if exc.errno in _DISK_FULL or code in (39, 112):
            return 'low_disk_space'
        if isinstance(exc, PermissionError) or code in (32, 33):
            return 'file_locked'
    return 'check_failed' if isinstance(exc, zipfile.BadZipFile) else 'unknown'


def error_cause(exc):
    """The closed cause of an exception, from its type and codes along the chain it was
    raised from (`raise ... from None` keeps the original in `__context__`), never from
    its message."""
    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        reason = getattr(exc, 'usage_reason', 'unknown')
        if reason == 'unknown':
            reason = _type_cause(exc)
        if reason != 'unknown' and reason in ERROR_REASONS:
            return reason
        exc = exc.__cause__ or exc.__context__
    return 'unknown'


def log_cause(lines):
    """The closed cause the end of an installation log proves, or 'unknown'."""
    lines = [str(line) for line in lines]
    start = max((i + 1 for i, line in enumerate(lines) if _SETTLED.search(line)), default=0)
    text = '\n'.join(lines[start:])
    return next((reason for reason, pattern in _LOG_CAUSES if pattern.search(text)), 'unknown')


def _kind(action):
    from .. import setup_installer as installer
    if action in _KINDS:
        return _KINDS[action]
    spec = installer.model_download_spec(action) or {}
    if installer.plugin_action_spec(action) is not None or spec.get('plugin'):
        return 'install_plugin_tool'
    if spec:
        return 'install_image_model'
    return ('install_comfyui_nodes' if action in installer._ALL_NODE_PACKS
            else 'install_quality_tools')


def _record(ticket, action, result, reason='none', stage=None):
    if ticket is None:
        return
    try:
        finish_operation(ticket, 'setup', _kind(action), result,
                         'none' if reason == 'none' else reason_code(reason), reason,
                         context=operation_context(execution='local'), stage=stage)
    except Exception:
        pass    # Diagnostics never change what an installation does.


def refused(action, exc):
    """An installation turned away before any work."""
    _record(operation_ticket(), action, 'failed', error_cause(exc), 'validation')


def accepted(ticket, action):
    _record(ticket, action, 'accepted')


def finished(action, run, error=None):
    """The one outcome of an accepted installation: its ticket leaves the run here."""
    ticket = run.pop('usage', None)
    if run['state'] == 'success':
        _record(ticket, action, 'completed')
    elif run['state'] == 'cancelled':
        _record(ticket, action, 'cancelled',
                stage='downloading' if action == 'ollama_model' else 'installing')
    elif ticket is not None:
        reason = 'manual_steps_needed' if run.get('manual_steps') else error_cause(error)
        if reason == 'unknown':
            reason = log_cause(run['log'])
        downloading = reason in {'network_unavailable', 'access_denied', 'download_refused'}
        _record(ticket, action, 'failed', reason, 'downloading' if downloading else 'installing')
