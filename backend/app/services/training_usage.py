"""Process-local, opt-in training receipts. No run identity is sent remotely.

The caller serializes completion with Stop using the training queue lock.
Restarted servers do not invent outcomes for watchers that no longer exist.
"""
import threading

from ..usage_statistics import TRAINING_CRASH_REASONS, finish_operation, operation_context

_lock = threading.Lock()
_runs = {}
# The error code each crash cause reports under; any other cause is generic.
_CRASH_CODES = {
    'training_gpu_out_of_memory': 'out_of_memory',
    'training_ram_out_of_memory': 'out_of_memory',
    'training_dependency_missing': 'dependency_missing',
    'training_model_download_failed': 'unavailable',
    'training_model_access_denied': 'unavailable',
}
# The phases training_crash.phase can read off a log (all in FAILURE_STAGES).
_CRASH_STAGES = ('downloading', 'preparation', 'generation', 'training')


def register(run_token, ticket, *, model_family=None):
    if ticket is not None:
        with _lock:
            _runs[run_token] = [ticket, False, operation_context(execution='local', model_family=model_family)]


def cancelled(run_token):
    with _lock:
        if run_token in _runs:
            _runs[run_token][1] = True


def discard(run_token):
    with _lock:
        _runs.pop(run_token, None)


def finish(run_token, returncode, *, resume_failed=False, cause=None, stage=None):
    """`cause`: the closed reason training_crash.classify read off the log, or
    None when it proved none (then training_process_failed). `stage`: the phase
    training_crash.phase read there (else training; unknown for a stopped run, which
    nothing proves had reached training)."""
    with _lock:
        receipt = _runs.pop(run_token, None)
    if receipt is None:
        return
    ticket, was_cancelled, context = receipt
    if was_cancelled:
        result, code, reason = 'cancelled', 'none', 'none'
    elif resume_failed or returncode not in (0, None):
        result, code = 'failed', 'operation_failed'
        reason = 'training_resume_failed' if resume_failed else 'training_process_failed'
        if not resume_failed and isinstance(cause, str) and cause in TRAINING_CRASH_REASONS:
            reason, code = cause, _CRASH_CODES.get(cause, 'operation_failed')
    elif returncode == 0:
        result, code, reason = 'completed', 'none', 'none'
    else:
        return  # An unknown exit code is not proof of completion.
    if resume_failed:
        stage = 'preparation'
    elif stage not in _CRASH_STAGES:
        stage = 'unknown' if was_cancelled else 'training'
    finish_operation(ticket, 'training', 'train_run', result, code, reason,
                     context=context, stage=stage)
