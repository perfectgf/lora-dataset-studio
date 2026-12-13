"""Observe committed core Studio/Cloud states, without changing their workers.

Run/job IDs stay in this bounded process-local map; only closed categories go
to the recorder. Old/recovered runs and rolled-back work produce no outcome.
The public Cloud host SDK exposes these same mapped classes to the plugin.
"""
from collections import OrderedDict
import json
import threading
import time

from flask import current_app, has_app_context
from sqlalchemy import event, inspect
from sqlalchemy.orm import Session

from .usage_statistics import CLOUD_FAILURE_REASONS, finish_operation, operation_context

_PENDING = 'lds_usage_committed_states'
_EXTENSION = 'lds_usage_lifecycle'
_MAX_TRACKED = 4096
_LISTENERS_LOCK = threading.Lock()
_STUDIO_PHASES = {'pending': 'queued', 'processing': 'preparation',
                  'sent_to_comfy': 'generation', 'completed': 'saving'}
_CLOUD_PHASES = {'preparing': 'preparation', 'provisioning': 'provisioning',
                 'uploading': 'uploading', 'training': 'training',
                 'downloading': 'downloading', 'terminating': 'terminating'}
# Key of the closed failure class the Cloud Training plugin stamps in train_params.
_CLOUD_CAUSE = 'usage_failure_cause'


def _object_json(value):
    try:
        decoded = json.loads(value or '{}')
        return decoded if isinstance(decoded, dict) else {}
    except (ValueError, TypeError):
        return {}


class LifecycleObserver:
    def __init__(self, service):
        self.service = service
        self._lock = threading.RLock()
        self._runs = OrderedDict()

    def accept(self, kind, key, is_new, status, context, ticket, facts=None, cause=None):
        lane = 'studio' if kind in {'queue', 'image'} else 'cloud'
        identity = (lane, key)
        with self._lock:
            receipt = self._runs.get(identity)
            phases = _STUDIO_PHASES if lane == 'studio' else _CLOUD_PHASES
            initial = 'pending' if lane == 'studio' else 'preparing'
            if is_new and kind != 'image' and status == initial and ticket is not None:
                if ticket[1] != self.service.consent_generation():
                    return
                if receipt is None:
                    receipt = {'ticket': ticket, 'context': context, 'stage': phases[status]}
                    self._runs[identity] = receipt
                    while len(self._runs) > _MAX_TRACKED:
                        self._runs.popitem(last=False)
                    feature, action = ('studio', 'generate') if lane == 'studio' else ('training', 'train_start')
                    self.service.activity(feature)
                    finish_operation(ticket, feature, action, 'accepted', context=context)
            if receipt is None:
                return
            if status == 'deleted':
                self._runs.pop(identity, None)
                return
            if kind != 'image' and status in phases:
                receipt['stage'] = phases[status]
                # Cloud reservation params can be completed in a later commit.
                if context['model_family'] != 'unknown':
                    receipt['context'] = context
                return
            result = None
            # A cloud stop carries a cause only when the user did not ask for it.
            if status == 'cancelled' or (kind == 'cloud' and status == 'stopped' and not cause):
                result = 'cancelled'
            elif kind == 'image' and status == 'done':
                result = 'completed'
            elif kind == 'cloud' and status == 'done':
                result = 'completed'
            elif status in {'failed', 'error', 'error_pod_kept'} or (kind == 'cloud' and status == 'stopped'):
                result = 'failed'
            if result is None:
                return
            if lane == 'studio' and result == 'failed':
                result, receipt['stage'], studio_reason = _studio_failure(receipt['stage'], facts)
            self._runs.pop(identity, None)
            code, reason = 'none', 'none'
            if result == 'failed':
                code = 'operation_failed'
                reason = ((cause if cause in CLOUD_FAILURE_REASONS else 'cloud_training_failed')
                          if lane == 'cloud' else
                          studio_reason)
            feature, action = ('studio', 'generate') if lane == 'studio' else ('training', 'train_run')
            finish_operation(receipt['ticket'], feature, action, result, code, reason,
                             context=receipt['context'], stage=receipt['stage'])


_STUDIO_TAG_REASONS = {'lost': 'studio_comfyui_restarted', 'refused': 'studio_workflow_refused',
                       'unreachable': 'studio_comfyui_unreachable'}


def _studio_failure(stage, facts):
    """(result, stage, reason) of a failed Studio cell, from its queue job's facts.

    The worker claims, maps and recovers its queue row with Query.update(), which
    this flush listener never sees. Without the row's own facts every failure kept
    the 'queued' stage, and a render the person cancelled counted as a failure.
    """
    if facts is None:
        return 'failed', stage, ('studio_result_save_failed' if stage == 'saving' else
                                 'studio_generation_failed')
    if stage == 'saving' or facts['status'] == 'completed':
        return 'failed', 'saving', 'studio_result_save_failed'
    stage = 'generation' if facts['sent'] else 'preparation' if facts['started'] else 'queued'
    if facts['status'] == 'cancelled' and facts['tag'] != 'lost':
        return 'cancelled', stage, 'none'
    return 'failed', stage, _STUDIO_TAG_REASONS.get(facts['tag'], 'studio_generation_failed')


def _studio_facts(session, obj, queue_model):
    """Closed facts about the queue job behind a failing Studio row, or None.

    Only LDS's own fixed labels are read from the stored message, never its text.
    Never raises: a missing fact only costs the stage its precision.
    """
    try:
        from sqlalchemy import select
        with session.no_autoflush:
            if isinstance(obj, queue_model):
                row = (obj.status, obj.started_at, obj.comfyui_prompt_id, obj.error_message)
            else:
                row = session.execute(
                    select(queue_model.status, queue_model.started_at,
                           queue_model.comfyui_prompt_id, queue_model.error_message)
                    .where(queue_model.job_id == obj.job_id)).first()
        if row is None:
            return None
        from .job_queue import COMFYUI_LOST_MESSAGE
        status, started, prompt_id, message = row
        message = message if isinstance(message, str) else ''
        tag = ('lost' if message == COMFYUI_LOST_MESSAGE else
               'refused' if message.startswith('WORKFLOW_INVALIDE') else
               'unreachable' if message.startswith('COMFYUI_UNREACHABLE') else None)
        return {'status': status, 'started': started is not None, 'sent': bool(prompt_id),
                'tag': tag}
    except Exception:
        return None


def _capture(session, _flush_context):
    try:
        if not has_app_context():
            return
        observer = current_app.extensions.get(_EXTENSION)
        if observer is None:
            return
        generation = observer.service.consent_generation()
        if generation is None and not observer._runs:
            return
        from .models import CloudTrainingRun, ImageGenerationQueue, LoraTestImage
        transaction = session.get_nested_transaction() or session.get_transaction()
        pending = session.info.setdefault(_PENDING, [])
        objects = (*session.new, *session.dirty, *session.deleted)
        # Queue completion establishes the saving phase before image callbacks.
        for obj in sorted(objects, key=lambda row: isinstance(row, LoraTestImage)):
            if not isinstance(obj, (CloudTrainingRun, ImageGenerationQueue, LoraTestImage)):
                continue
            is_new = obj in session.new
            deleted = obj in session.deleted
            state = inspect(obj)
            if not is_new and not deleted and not state.attrs.status.history.has_changes():
                continue
            status = 'deleted' if deleted else obj.status
            cause = None
            if isinstance(obj, CloudTrainingRun):
                kind, key = 'cloud', obj.id
                params = _object_json(obj.train_params)
                context = operation_context(execution='cloud', model_family=params.get('train_type'))
                # Only a member of the closed set survives (see accept).
                cause = params.get(_CLOUD_CAUSE) if isinstance(params.get(_CLOUD_CAUSE), str) else None
                if status == 'stopped':
                    # Only the user's Stop stamps stop_requested_at. Any other stop
                    # (runtime cap, freeze or upload-stall watchdog) is a failure.
                    cause = None if obj.stop_requested_at is not None else (cause or 'cloud_training_failed')
            elif isinstance(obj, ImageGenerationQueue):
                metadata = _object_json(obj.job_metadata)
                if metadata.get('is_lora_test') is not True:
                    continue
                kind, key = 'queue', obj.job_id
                context = operation_context(execution='local', model_family=metadata.get('family'))
            else:
                kind, key = 'image', obj.job_id
                context = operation_context(execution='local')
            if key is None:
                continue
            ticket = (observer.service, generation, time.monotonic()) if is_new and generation else None
            facts = (_studio_facts(session, obj, ImageGenerationQueue)
                     if kind != 'cloud' and status in {'failed', 'error'} else None)
            pending.append((transaction, observer,
                            (kind, key, is_new, status, context, ticket, facts, cause)))
    except Exception:
        # Diagnostics must neither fail nor log the application's transaction.
        session.info.pop(_PENDING, None)


def _committed(session):
    if session.in_nested_transaction():
        return  # A released savepoint is not a durable outer commit.
    for _transaction, observer, snapshot in session.info.pop(_PENDING, []):
        try:
            observer.accept(*snapshot)
        except Exception:
            pass


def _rolled_back(session, previous_transaction):
    def affected(transaction):
        while transaction is not None:
            if transaction is previous_transaction:
                return True
            transaction = transaction.parent
        return False
    pending = session.info.get(_PENDING)
    if pending is not None:
        session.info[_PENDING] = [entry for entry in pending if not affected(entry[0])]


def install(app):
    app.extensions[_EXTENSION] = LifecycleObserver(app.extensions['lds_usage_statistics'])
    with _LISTENERS_LOCK:
        for name, callback in (('after_flush', _capture), ('after_commit', _committed),
                               ('after_soft_rollback', _rolled_back)):
            if not event.contains(Session, name, callback):
                event.listen(Session, name, callback)
