"""Explicit operations and closed context categories; never raw request content."""
from flask import g, request

from .usage_statistics import begin_operation, finish_operation, operation_context, caption_context

# (feature, action, successful request means). Background work is ACCEPTED,
# not completed. Bank's worker separately reports its actual terminal outcome.
OPERATIONS = {
    'datasets.dataset_create': ('datasets', 'create', 'completed'),
    'datasets.dataset_import': ('datasets', 'import', 'completed'),
    'datasets.dataset_import_zip': ('datasets', 'import', 'completed'),
    'datasets.dataset_import_folder': ('datasets', 'import', 'completed'),
    'datasets.dataset_caption': ('datasets', 'caption', 'completed'),
    'datasets.dataset_export': ('datasets', 'export', 'completed'),
    'bank.bank_create': ('bank', 'create', 'completed'),
    'bank.bank_scan': ('bank', 'scan', 'accepted'),
    'bank.bank_caption': ('bank', 'caption', 'accepted'),
    'bank.bank_faces': ('bank', 'faces', 'accepted'),
    'bank.bank_score': ('bank', 'score', 'accepted'),
    'bank.bank_promote': ('bank', 'promote', 'accepted'),
    'training.dataset_train': ('training', 'train_start', 'accepted'),
    'training.dataset_train_enqueue': ('training', 'train_enqueue', 'accepted'),
    'training.dataset_train_continue': ('training', 'train_resume', 'accepted'),
    'setup_state.complete': ('setup', 'setup', 'completed'),
}

# Import route cause -> closed reason, in tie-break order. The routes count WHY each
# skipped file was refused (face_dataset_service.IMPORT_FAILURE_CAUSES); only those
# integers are read here, never a file name or a message.
_IMPORT_FAILURE_REASONS = (('unreadable', 'import_file_unreadable'),
                           ('too_large', 'import_file_too_large'))


def _import_refusal_reason(counts):
    """The dominant cause of an import's skipped files, or 'unknown' without counts."""
    reason, best = 'unknown', 0
    if isinstance(counts, dict):
        for cause, candidate in _IMPORT_FAILURE_REASONS:
            count = counts.get(cause)
            if type(count) is int and count > best:
                reason, best = candidate, count
    return reason


def install_hooks(app):
    @app.before_request
    def usage_operation_started():
        operation = OPERATIONS.get(request.endpoint)
        if operation and request.method in {'GET', 'POST'}:
            g.lds_usage_operation = (operation, begin_operation(operation[0]))
            try:
                body = request.get_json(silent=True) if request.is_json else None
                family = body.get('train_type') if isinstance(body, dict) else None
            except Exception:
                family = None  # Diagnostics must not change request handling.
            g.lds_usage_context = (caption_context() if operation[1] == 'caption' else
                                   operation_context(execution='local', model_family=family))

    @app.after_request
    def usage_operation_finished(response):
        tracked = getattr(g, 'lds_usage_operation', None)
        if tracked:
            (feature, action, success), ticket = tracked
            result, error = success, 'none'
            reason = 'none'
            status = response.status_code
            # Only known endpoints with small JSON responses. Strings in the
            # body are never copied or logged; these booleans describe outcome.
            data = None
            if response.is_json and not response.is_streamed and (response.content_length or 0) <= 65536:
                try:
                    data = response.get_json(silent=True)
                except (ValueError, TypeError):
                    pass
            if status >= 400 or (isinstance(data, dict) and (data.get('ok') is False or data.get('error'))):
                result = 'failed'
                error = {400: 'invalid_input', 404: 'not_found', 409: 'conflict',
                         429: 'busy', 502: 'unavailable', 503: 'unavailable',
                         504: 'timeout'}.get(status, 'operation_failed')
                error, reason = getattr(g, 'lds_usage_error', (error, 'unknown'))
            elif isinstance(data, dict) and (data.get('stopped') is True or data.get('cancelled') is True):
                result = 'cancelled'
            elif (action == 'import' and isinstance(data, dict)
                  and isinstance(data.get('failed'), (int, float)) and data['failed'] > 0):
                # Files refused one by one in a request that succeeded: never confused
                # with the HTTP error branch above, which keeps its own categories.
                result = 'partial' if data.get('imported', 0) else 'failed'
                error = 'operation_failed'
                reason = _import_refusal_reason(data.get('failed_reasons'))
            elif (action == 'caption' and isinstance(data, dict)
                  and isinstance(data.get('skipped'), (int, float)) and data['skipped'] > 0):
                result = 'partial' if data.get('captioned', 0) else 'failed'
                error = 'operation_failed'
                reason = 'caption_images_skipped'
            elif status == 202:
                result = 'accepted'
            if error != 'none' and reason == 'none':
                reason = 'unknown'
            finish_operation(ticket, feature, action, result, error, reason,
                             context=getattr(g, 'lds_usage_context', None))
        return response
