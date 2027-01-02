"""Opt-in product statistics. Closed vocabulary, no automatic content capture.

One process owns an LDS data folder. Preferences and the small bounded outbox
are atomically replaced together; no user database migration is needed. A
dedicated worker performs HTTPS, never an application request or GPU worker.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import threading
import time
import uuid

from .version import APP_VERSION

POLICY_VERSION = 2
RETENTION_POLICY = 'posthog_free_plan_v1'
COLLECTOR = 'https://eu.i.posthog.com/batch/'
MAX_EVENTS = 500
MAX_AGE = 7 * 86400
BATCH_SIZE = 50
MAX_ATTEMPTS = 5
FEATURES = frozenset({
    'datasets', 'bank', 'training', 'studio', 'gallery', 'setup',
    'plugins', 'settings', 'guide',
    # Any page a plugin adds, and the LDS Cloud page. Which plugin is never sent.
    'plugin_pages', 'lds_cloud',
})
# The five steps the Setup page shows, and what kind of component an installation
# puts in place: never which plugin or which file.
SETUP_STEPS = frozenset({'step_images', 'step_comfyui', 'step_vision', 'step_quality',
                         'step_trainer'})
SETUP_INSTALLS = frozenset({
    'install_trainer', 'install_vision_engine', 'install_vision_model',
    'install_quality_tools', 'install_image_model', 'install_comfyui_nodes',
    'install_plugin_tool',
})
ACTIONS = frozenset({
    'create', 'import', 'caption', 'export', 'generate', 'train',
    'scan', 'faces', 'score', 'framing', 'watermark', 'promote', 'setup',
    'semantic_index', 'semantic_dedup', 'text', 'angles', 'medium', 'pipeline',
    'train_start', 'train_resume', 'train_enqueue', 'train_run',
    'install', 'update', 'comfyui', 'models',
}) | SETUP_STEPS | SETUP_INSTALLS
# The last three are a state a page showed, not the outcome of an operation: kept
# apart so that an optional tool nobody installed never counts as a failure.
STATES = frozenset({'ready', 'blocked', 'skipped'})
RESULTS = frozenset({'completed', 'accepted', 'partial', 'failed', 'cancelled'}) | STATES
ERRORS = frozenset({
    'none', 'invalid_input', 'not_found', 'busy', 'unavailable',
    'out_of_memory', 'timeout', 'dependency_missing', 'operation_failed',
    'conflict',
})
# Dominant cause of the files an import skipped while the request itself succeeded:
# unreadable or unsupported format, or over the image size budget. An HTTP error
# never carries one of these (see usage_statistics_hooks.py).
IMPORT_REFUSAL_REASONS = frozenset({'import_file_unreadable', 'import_file_too_large'})
# Why a Studio cell ended without an image, from the fixed labels LDS itself puts on
# its queue job (see usage_lifecycle._studio_facts): ComfyUI refused the workflow,
# could not be reached, or restarted and lost the render.
STUDIO_FAILURE_REASONS = frozenset({'studio_comfyui_restarted', 'studio_workflow_refused',
                                    'studio_comfyui_unreachable'})
# Why a cloud training run failed (train_run, execution cloud). The Cloud Training
# plugin classifies its own failure and stamps the class on the run, which
# usage_lifecycle.py reads; a run without a class from this set stays
# 'cloud_training_failed'. The run's error text never leaves the machine.
CLOUD_FAILURE_REASONS = frozenset({
    'cloud_no_offer', 'cloud_rental_refused', 'cloud_dataset_changed',
    'cloud_local_disk_full', 'cloud_app_restarted', 'cloud_pod_boot_failed',
    'cloud_pod_lost', 'cloud_upload_failed', 'cloud_base_access_denied',
    'cloud_out_of_memory', 'cloud_pod_disk_full', 'cloud_no_progress',
    'cloud_runtime_cap', 'cloud_trainer_error', 'cloud_checkpoint_download_failed',
})
# Which check refused a local training launch, resume or queue request before any
# work started (operation_errors.TrainingRefusal / TrainingUnavailable). Some are
# questions the user answers (caption form, missing captions, caption quality,
# unverified weights): a refusal followed by an accepted launch is that answer.
TRAINING_REFUSAL_REASONS = frozenset({
    'training_no_images', 'training_images_missing', 'training_too_few_images',
    'training_uncaptioned', 'training_caption_quality', 'training_caption_form',
    'training_slider_prompts', 'low_disk_space', 'training_base_unavailable',
    'training_custom_weights', 'training_weights_unverified', 'training_toolkit_outdated',
    'training_model_access_denied',
    'training_toolkit_missing', 'training_toolkit_python', 'training_run_collision',
    'training_recipe_invalid', 'training_resume_unavailable', 'training_run_folder_locked',
    'training_start_failed',
})
# Why a local training process died, read off the end of its log by
# services/training_crash.py. training_process_failed stays the answer when the
# log proves no cause.
TRAINING_CRASH_REASONS = frozenset({
    'training_gpu_out_of_memory', 'training_ram_out_of_memory', 'training_disk_full',
    'training_model_file_damaged', 'training_model_download_failed',
    'training_model_access_denied', 'training_dependency_missing', 'training_gpu_error',
    'training_process_killed',
})
# Why a caption pass could not use the local vision engine, from the engine's own
# state (operation_errors.LocalLlmUnavailable): not installed, not running and not
# startable, vision model absent, an error answer, no answer in time. Plus a pass
# that ran but whose engine refused every image it was given (skipped > 0).
CAPTION_FAILURE_REASONS = frozenset({
    'vision_engine_missing', 'vision_engine_stopped', 'vision_model_missing',
    'vision_engine_failed', 'vision_engine_timeout', 'caption_images_skipped',
})
_CAPTION_PREPARATION_REASONS = frozenset({
    'vision_engine_missing', 'vision_engine_stopped', 'vision_model_missing'})
# What was missing before any work: on a Setup step, when the Studio opens or when it
# turns a launch away. Read from states LDS already holds (services/readiness_usage.py).
READINESS_REASONS = frozenset({
    'comfyui_not_configured', 'comfyui_folder_invalid', 'comfyui_unreachable',
    'comfyui_slow', 'comfyui_restart_needed', 'comfyui_nodes_missing',
    'image_model_missing', 'image_model_damaged', 'image_model_setting_invalid',
    'image_engine_missing', 'quality_tools_missing',
})
# Why an installation started from Setup, an LDS update or a plugin change stopped
# (services/install_usage.py). A full disk is 'low_disk_space', as for training.
CHANGE_FAILURE_REASONS = frozenset({
    'network_unavailable', 'access_denied', 'download_refused', 'file_locked',
    'package_unavailable', 'python_missing', 'git_missing', 'check_failed',
    'manual_steps_needed', 'local_changes', 'work_in_progress', 'managed_elsewhere',
    'machine_unsupported', 'install_folder_unusable', 'plugin_incompatible',
    'plugin_start_failed',
})
_DOWNLOAD_REASONS = frozenset({'network_unavailable', 'access_denied', 'download_refused'})
_REFUSED_CHANGES = frozenset({
    'git_missing', 'local_changes', 'work_in_progress', 'managed_elsewhere',
    'machine_unsupported', 'plugin_incompatible'})
# The error code each of these reports under; any other cause is a plain conflict
# with the state of this installation.
_REASON_CODES = {
    'comfyui_not_configured': 'dependency_missing', 'comfyui_unreachable': 'unavailable',
    'comfyui_slow': 'timeout', 'image_model_missing': 'dependency_missing',
    'comfyui_nodes_missing': 'dependency_missing', 'image_engine_missing': 'dependency_missing',
    'quality_tools_missing': 'dependency_missing', 'vision_engine_missing': 'dependency_missing',
    'vision_model_missing': 'dependency_missing', 'vision_engine_stopped': 'unavailable',
    'training_toolkit_missing': 'dependency_missing', 'network_unavailable': 'unavailable',
    'access_denied': 'unavailable', 'download_refused': 'unavailable',
    'package_unavailable': 'dependency_missing', 'python_missing': 'dependency_missing',
    'git_missing': 'dependency_missing', 'check_failed': 'operation_failed',
    'plugin_start_failed': 'operation_failed', 'work_in_progress': 'busy',
    'install_folder_unusable': 'invalid_input', 'unknown': 'operation_failed',
}
ERROR_REASONS = frozenset({
    'none', 'unknown', 'training_already_running', 'caption_backend_unavailable',
    'gpu_busy', 'dataset_busy', 'bank_busy', 'ollama_fence_blocked',
    'bank_name_required', 'bank_folder_unavailable', 'bank_dataset_folder_conflict',
    'bank_image_limit', 'training_process_failed', 'training_resume_failed',
    'studio_generation_failed', 'studio_result_save_failed', 'cloud_training_failed',
}) | (IMPORT_REFUSAL_REASONS | STUDIO_FAILURE_REASONS | CLOUD_FAILURE_REASONS
      | TRAINING_REFUSAL_REASONS | TRAINING_CRASH_REASONS | CAPTION_FAILURE_REASONS
      | READINESS_REASONS | CHANGE_FAILURE_REASONS)
CONTEXT_VALUES = {
    'execution': frozenset({'local', 'cloud', 'unknown'}),
    'model_family': frozenset({'zimage', 'krea', 'flux2klein', 'sdxl', 'flux',
                               'anima', 'qwenimage21', 'moss', 'ideogram46', 'ltx',
                               'unknown'}),
    'caption_backend': frozenset({'ollama', 'lmstudio', 'unknown'}),
}
FAILURE_STAGES = frozenset({'none', 'unknown', 'validation', 'queued', 'preparation',
                          'provisioning', 'uploading', 'generation', 'training',
                          'downloading', 'installing', 'saving', 'terminating'})


def operation_context(*, execution=None, model_family=None, caption_backend=None):
    """Only fixed categories survive; never infer a family from a file name."""
    values = {'execution': execution, 'model_family': model_family, 'caption_backend': caption_backend}
    return {key: value if isinstance(value, str) and value in CONTEXT_VALUES[key] else 'unknown'
            for key, value in values.items()}


def caption_context():
    try:
        from .services.vision_llm import provider
        return operation_context(execution='local', caption_backend=provider())
    except Exception:
        return operation_context(execution='local')


def failure_stage(error_code, error_reason):
    if not isinstance(error_code, str) or not isinstance(error_reason, str):
        return 'unknown'
    if error_reason in {'caption_backend_unavailable', 'training_resume_failed'}:
        return 'preparation'
    if error_reason in CAPTION_FAILURE_REASONS:
        return 'preparation' if error_reason in _CAPTION_PREPARATION_REASONS else 'generation'
    if error_reason.startswith('bank_') and error_reason not in {'bank_busy'}:
        return 'validation'
    if error_reason in IMPORT_REFUSAL_REASONS:
        return 'validation'
    if error_reason in _DOWNLOAD_REASONS:
        return 'downloading'
    if error_reason in READINESS_REASONS or error_reason in _REFUSED_CHANGES:
        return 'validation'
    if error_reason in CHANGE_FAILURE_REASONS:
        return 'preparation'
    if error_code in {'invalid_input', 'not_found', 'busy', 'conflict'}:
        return 'validation'
    return 'unknown'


def reason_code(reason):
    return _REASON_CODES.get(reason, 'conflict')


_DURATION_LIMITS = (1, 10, 60, 600, 1800, 3600, 3 * 3600, 8 * 3600)
DURATIONS = ('under_1s', '1_to_10s', '10_to_60s', '1_to_10m', '10_to_30m', '30_to_60m',
             '1_to_3h', '3_to_8h', 'over_8h')
# Still valid in an outbox written before the ranges above ten minutes were split.
_LEGACY_DURATIONS = ('over_10m',)
# Accepted changes whose outcome only the next start of LDS knows.
DEFERRED = {'update': ('settings', 'update'), 'plugin_install': ('plugins', 'install'),
            'plugin_update': ('plugins', 'update')}
EVENTS = frozenset({'lds_active_day', 'lds_feature_used', 'lds_action_result'})


def _iso(stamp):
    return datetime.fromtimestamp(stamp, timezone.utc).isoformat()


def _day(stamp):
    return _iso(stamp)[:10]


def _uuid(value):
    try:
        return str(uuid.UUID(str(value))) == value
    except (ValueError, TypeError, AttributeError):
        return False


def _empty():
    return {'choice': None, 'installation_id': None, 'generation': None,
            'binding': None, 'events': [], 'active_day': None,
            'first_active_day': None, 'feature_days': {}, 'deferred': {},
            'last_sent_at': None}


def _valid_row(row):
    """Validate disk state again at the send boundary, not just incoming calls."""
    if not isinstance(row, dict) or not _uuid(row.get('uuid')):
        return False
    if row.get('event') not in EVENTS:
        return False
    if type(row.get('time')) not in (int, float) or not 0 < row['time'] < 1e11:
        return False
    if type(row.get('attempts')) is not int or not 0 <= row['attempts'] < MAX_ATTEMPTS:
        return False
    props = row.get('properties')
    if not isinstance(props, dict):
        return False
    if (not isinstance(row.get('version'), str)
            or not re.fullmatch(r'[0-9.]{1,30}', row['version'])
            or not isinstance(row.get('first_active_day'), str)
            or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', row['first_active_day'])
            or row.get('environment') not in {'production', 'test'}
            or row.get('os') not in {'windows', 'linux', 'macos', 'other'}):
        return False
    expected = {'feature'} if row['event'] == 'lds_feature_used' else set()
    if row['event'] == 'lds_action_result':
        expected = {'feature', 'action', 'result', 'error_code', 'duration_bucket'}
        # Already queued events from older builds remain valid after an update.
        if 'error_reason' in props:
            expected.add('error_reason')
        expected.update(key for key in (*CONTEXT_VALUES, 'failure_stage') if key in props)
    return (set(props) == expected and all(isinstance(value, str) for value in props.values())
            and ('feature' not in props or props['feature'] in FEATURES)
            and ('action' not in props or props['action'] in ACTIONS)
            and ('result' not in props or props['result'] in RESULTS)
            and ('error_code' not in props or props['error_code'] in ERRORS)
            and ('error_reason' not in props or props['error_reason'] in ERROR_REASONS)
            and all(key not in props or props[key] in values for key, values in CONTEXT_VALUES.items())
            and ('failure_stage' not in props or props['failure_stage'] in FAILURE_STAGES)
            and ('duration_bucket' not in props
                 or props['duration_bucket'] in (*DURATIONS, *_LEGACY_DURATIONS)))


def _post_batch(payload):
    import requests
    # No .netrc credentials, redirects, cookies or application auth headers.
    with requests.Session() as session:
        session.trust_env = False
        response = session.post(
            COLLECTOR, json=payload, timeout=(3, 5), allow_redirects=False,
            stream=True, headers={'User-Agent': 'LDS-Usage-Statistics/1'})
        try:
            return 200 <= response.status_code < 300
        finally:
            response.close()


class UsageStatistics:
    def __init__(self, data_dir, *, project_token='', environment='production',
                 start_worker=True, sender=None, clock=None):
        self.path = Path(data_dir) / 'usage-statistics.json'
        self.token = project_token
        self.environment = environment
        self.configured = bool(
            isinstance(project_token, str)
            and re.fullmatch(r'phc_[A-Za-z0-9_-]{10,200}', project_token)
            and environment in {'production', 'test'})
        self.binding = hashlib.sha256(
            f'{project_token}:{POLICY_VERSION}:{RETENTION_POLICY}:{environment}'.encode()).hexdigest()
        self._lock = threading.RLock()
        self._send_lock = threading.Lock()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread = None
        self._automatic = start_worker
        self._sender = sender or _post_batch
        self._clock = clock or time.time
        self._state = _empty()
        self._next_send = 0
        self._failures = 0
        # States pages showed, in memory only: waiting for a real interaction with
        # their page, then already reported on this UTC day.
        self._observed = {}
        self._reported = (None, set())
        self._context = {
            'schema_version': POLICY_VERSION,
            '$process_person_profile': False,
            '$geoip_disable': True,
        }
        self._load()
        if self.enabled:
            self._ensure_worker()

    def _load(self):
        try:
            if self.path.stat().st_size > 1024 * 1024:
                return
            saved = json.loads(self.path.read_text(encoding='utf-8'))
            if not isinstance(saved, dict):
                return
            if saved.get('choice') == 'disabled':
                self._state['choice'] = 'disabled'
            elif (saved.get('choice') == 'enabled' and self.configured
                  and saved.get('binding') == self.binding
                  and _uuid(saved.get('installation_id'))
                  and _uuid(saved.get('generation'))):
                self._state.update({key: saved.get(key) for key in (
                    'choice', 'installation_id', 'generation', 'binding')})
                now = self._clock()
                self._state['events'] = [row for row in saved.get('events', [])
                                         if _valid_row(row) and now - MAX_AGE < row['time'] <= now][-MAX_EVENTS:]
                # Dedupe metadata is local only, never transmitted.
                today = _day(now)
                self._state['active_day'] = today if saved.get('active_day') == today else None
                first = saved.get('first_active_day')
                if isinstance(first, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}', first):
                    self._state['first_active_day'] = first
                days = saved.get('feature_days', {})
                self._state['feature_days'] = {
                    feature: today for feature in FEATURES
                    if isinstance(days, dict) and days.get(feature) == today}
                deferred = saved.get('deferred')
                self._state['deferred'] = {
                    name: deferred[name] for name in DEFERRED
                    if isinstance(deferred, dict) and type(deferred.get(name)) in (int, float)
                    and now - MAX_AGE < deferred[name] <= now}
                last = saved.get('last_sent_at')
                if isinstance(last, str) and re.fullmatch(r'[0-9T:+.\-]{20,40}', last):
                    self._state['last_sent_at'] = last
        except (OSError, ValueError, TypeError, KeyError):
            # Corrupt/unreadable consent must never turn collection on.
            self._state = _empty()

    @property
    def enabled(self):
        return self.configured and self._state['choice'] == 'enabled'

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix('.tmp')
        try:
            tmp.write_text(json.dumps(self._state, separators=(',', ':')), encoding='utf-8')
            os.replace(tmp, self.path)
        finally:
            tmp.unlink(missing_ok=True)

    def status(self):
        with self._lock:
            return {'configured': self.configured, 'enabled': self.enabled,
                    'choice': self._state['choice'], 'policy_version': POLICY_VERSION,
                    'recipient': 'PostHog Cloud EU', 'retention_policy': RETENTION_POLICY,
                    'queued_events': len(self._state['events']),
                    'last_sent_at': self._state['last_sent_at']}

    def set_enabled(self, enabled):
        if enabled and not self.configured:
            raise ValueError('Usage statistics are not available in this build.')
        # Serialize opt-out against HTTPS. Once this call returns, no earlier
        # batch is still being sent. It never changes application operations.
        with self._send_lock, self._lock:
            previous = self._state
            if enabled and self.enabled:
                return self.status()
            self._state = _empty()
            self._state['choice'] = 'enabled' if enabled else 'disabled'
            if enabled:
                self._state.update(installation_id=str(uuid.uuid4()),
                                   generation=str(uuid.uuid4()), binding=self.binding)
            try:
                self._save()
            except OSError:
                # A failed opt-out stops THIS process too, but the API reports
                # failure so it cannot promise persistence after restart.
                if enabled:
                    self._state = previous
                raise
            self._next_send = 0
            self._failures = 0
            self._observed.clear()
            self._reported = (None, set())
        if enabled:
            self._ensure_worker()
        return self.status()

    def consent_generation(self):
        with self._lock:
            return self._state['generation'] if self.enabled else None

    def _queue(self, event, properties, now):
        if not self._state['first_active_day']:
            self._state['first_active_day'] = _day(now)
        self._state['events'].append({
            'uuid': str(uuid.uuid4()), 'event': event, 'properties': properties,
            'version': APP_VERSION,
            'environment': self.environment,
            'first_active_day': self._state['first_active_day'],
            'os': {'win32': 'windows', 'linux': 'linux', 'darwin': 'macos'}.get(sys.platform, 'other'),
            'time': now, 'attempts': 0})
        self._state['events'] = [row for row in self._state['events']
                                 if row['time'] > now - MAX_AGE][-MAX_EVENTS:]

    def _activity(self, feature, now):
        today = _day(now)
        if self._state['active_day'] != today:
            self._queue('lds_active_day', {}, now)
            self._state['active_day'] = today
        if self._state['feature_days'].get(feature) != today:
            self._queue('lds_feature_used', {'feature': feature}, now)
            self._state['feature_days'][feature] = today

    def activity(self, feature):
        with self._lock:
            if not self.enabled or feature not in FEATURES:
                return
            now = self._clock()
            self._activity(feature, now)
            self._save()
            self._report_observed(feature, now)

    def observe(self, feature, action, result, error_reason='none', *, context=None):
        """A state a page showed: a Setup step, whether the Studio can generate.

        Reported once per UTC day and outcome, and only once that page has seen a
        real interaction that day: an open tab still reports nothing by itself."""
        with self._lock:
            if not self.enabled or result not in STATES:
                return
            now = self._clock()
            self._observed[(feature, action)] = (_day(now), result, error_reason, context)
            self._report_observed(feature, now)

    def _report_observed(self, feature, now):
        today = _day(now)
        if self._state['feature_days'].get(feature) != today:
            return
        if self._reported[0] != today:
            self._reported = (today, set())
        for key in [key for key in self._observed if key[0] == feature]:
            day, result, reason, context = self._observed.pop(key)
            mark = (*key, result, reason, (context or {}).get('model_family'))
            if day != today or mark in self._reported[1]:
                continue
            self._reported[1].add(mark)
            self.operation(self._state['generation'], *key, result,
                           context=context or operation_context(execution='local'),
                           error_code='none' if reason == 'none' else reason_code(reason),
                           error_reason=reason)

    def defer(self, generation, name):
        """A change is in place and LDS must restart to run it. The mark is kept with
        the consent it was made under: withdrawing erases both."""
        with self._lock:
            if (self.enabled and generation is not None and name in DEFERRED
                    and generation == self._state['generation']):
                self._state['deferred'][name] = self._clock()
                self._save()

    def settle(self, name, result, error_reason='none'):
        """Report a deferred change, once, when LDS starts again."""
        with self._lock:
            since = self._state['deferred'].pop(name, None) if self.enabled else None
            if since is not None:
                self.operation(self._state['generation'], *DEFERRED[name], result,
                               seconds=max(0, self._clock() - since),
                               context=operation_context(execution='local'),
                               error_code='none' if error_reason == 'none' else reason_code(error_reason),
                               error_reason=error_reason,
                               stage='preparation' if result == 'failed' else None)

    def operation(self, generation, feature, action, result, *, seconds=0,
                  error_code='none', error_reason='none', context=None, stage=None):
        context = operation_context() if context is None else context
        if (not isinstance(context, dict) or set(context) != set(CONTEXT_VALUES)
                or any(not isinstance(value, str) or value not in CONTEXT_VALUES[key]
                       for key, value in context.items())):
            return
        if result in {'failed', 'partial'}:
            stage = stage or failure_stage(error_code, error_reason)
        elif result != 'cancelled':
            stage = None
        stage = stage or 'none'
        if not isinstance(stage, str) or stage not in FAILURE_STAGES:
            return
        with self._lock:
            if (not self.enabled or generation is None
                    or generation != self._state['generation']
                    or feature not in FEATURES or action not in ACTIONS
                    or result not in RESULTS or error_code not in ERRORS
                    or error_reason not in ERROR_REASONS):
                return
            bucket = DURATIONS[sum(seconds >= limit for limit in _DURATION_LIMITS)]
            self._queue('lds_action_result', {
                'feature': feature, 'action': action, 'result': result,
                'error_code': error_code, 'error_reason': error_reason,
                'duration_bucket': bucket, 'failure_stage': stage, **context}, self._clock())
            self._save()

    def _ensure_worker(self):
        if not self._automatic:
            return
        with self._lock:
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, daemon=True,
                                                name='lds-usage-statistics')
                self._thread.start()

    def send_soon(self):
        """This process is about to exit for an update. If the new version never
        starts, only what was already sent can tell."""
        with self._lock:
            if not self._failures:
                self._next_send = 0
        self._wake.set()

    def _run(self):
        while True:
            self._wake.wait(60)
            if self._stop.is_set():
                return
            self._wake.clear()
            try:
                self.flush_once()
            except Exception:
                # Analytics must never take down the worker or log payloads.
                pass

    def close(self):
        self._stop.set()
        self._wake.set()

    def flush_once(self):
        with self._send_lock:
            with self._lock:
                now = self._clock()
                if not self.enabled or now < self._next_send:
                    return False
                self._state['events'] = [row for row in self._state['events']
                                         if _valid_row(row) and now - MAX_AGE < row['time'] <= now]
                rows = self._state['events'][:BATCH_SIZE]
                if not rows:
                    return False
                ids = {row['uuid'] for row in rows}
                batch = [{'uuid': row['uuid'], 'event': row['event'],
                          'distinct_id': self._state['installation_id'],
                          'timestamp': _iso(row['time']),
                          'properties': {**self._context, 'app_version': row['version'],
                                         'environment': row['environment'],
                                         'first_active_day': row['first_active_day'],
                                         'os': row['os'], **row['properties']}}
                         for row in rows]
                # Persist the attempt BEFORE I/O: process crashes cannot cause
                # infinite retries, and UUIDs stay the same across retries.
                for row in rows:
                    row['attempts'] += 1
                self._save()
            try:
                success = bool(self._sender({'api_key': self.token, 'batch': batch}))
            except Exception:
                success = False
            with self._lock:
                if success:
                    self._state['events'] = [row for row in self._state['events'] if row['uuid'] not in ids]
                    self._state['last_sent_at'] = _iso(now)
                    self._failures = 0
                else:
                    self._failures += 1
                    self._state['events'] = [row for row in self._state['events'] if row['attempts'] < MAX_ATTEMPTS]
                self._next_send = now + min(3600, 60 * 2 ** min(self._failures, 6))
                self._save()
                return success


def install(app):
    """A missing collector leaves both network collection and the prompt off."""
    settings = {}
    try:
        settings = json.loads(Path(__file__).with_name('usage_statistics_config.json').read_text(encoding='utf-8'))
        if not isinstance(settings, dict):
            settings = {}
    except (OSError, ValueError):
        pass
    token = os.environ.get('LDS_USAGE_PROJECT_TOKEN', settings.get('project_token', ''))
    if os.environ.get('LDS_USAGE_DISABLED', '').lower() in {'1', 'true', 'yes'}:
        token = ''
    app.extensions['lds_usage_statistics'] = UsageStatistics(
        app.config['LDS_DATA_DIR'], project_token=token,
        environment=os.environ.get('LDS_USAGE_ENVIRONMENT', 'production'),
        start_worker=not app.config.get('TESTING'))
    # The files of an accepted update were in place: LDS started again on them.
    settle_operation(app, 'update', 'completed')
    from .usage_statistics_hooks import install_hooks
    install_hooks(app)
    from .usage_lifecycle import install as install_lifecycle
    install_lifecycle(app)


def current():
    from flask import current_app, has_app_context
    return current_app.extensions.get('lds_usage_statistics') if has_app_context() else None


def operation_ticket():
    """Consent captured now, without counting a day of activity: for an installation,
    an update or a refusal, which the page the person is on already accounts for."""
    try:
        service = current()
        generation = service.consent_generation() if service is not None else None
        return (service, generation, time.monotonic()) if generation else None
    except Exception:
        return None


def begin_operation(feature):
    """Capture consent at START: an opt-in never uploads older work."""
    ticket = operation_ticket()
    if ticket is not None:
        try:
            ticket[0].activity(feature)
        except Exception:
            return None
    return ticket


def defer_operation(ticket, name):
    """The change is in place; its outcome is known at the next start (DEFERRED)."""
    if ticket is None:
        return
    try:
        service, generation, _started = ticket
        service.defer(generation, name)
        service.send_soon()
    except Exception:
        pass


def settle_operation(app, name, result, error_reason='none'):
    try:
        app.extensions['lds_usage_statistics'].settle(name, result, error_reason)
    except Exception:
        pass


def error_categories(exc):
    """Never inspect or forward exception messages, paths or model names."""
    code = getattr(exc, 'usage_error_code', None)
    reason = getattr(exc, 'usage_error_reason', None)
    if not isinstance(code, str) or code not in ERRORS or code == 'none':
        code = ('invalid_input' if isinstance(exc, ValueError) else
                'timeout' if isinstance(exc, TimeoutError) else 'operation_failed')
    if not isinstance(reason, str) or reason not in ERROR_REASONS or reason == 'none':
        reason = 'unknown'
    return code, reason


def record_operation_error(exc):
    from flask import g, has_request_context
    if has_request_context():
        g.lds_usage_error = error_categories(exc)


def record_refusal(reason, *, model_family=None):
    """The closed reason this request is turned away for; an unnamed one changes nothing."""
    from flask import g, has_request_context
    if reason in ERROR_REASONS - {'none', 'unknown'} and has_request_context():
        g.lds_usage_error = (reason_code(reason), reason)
        if model_family:
            g.lds_usage_context = operation_context(execution='local', model_family=model_family)


def finish_operation(ticket, feature, action, result, error_code='none', error_reason='none', *,
                     context=None, stage=None):
    if ticket is None:
        return
    try:
        service, generation, started = ticket
        service.operation(generation, feature, action, result,
                          seconds=max(0, time.monotonic() - started), error_code=error_code,
                          error_reason=error_reason, context=context, stage=stage)
    except Exception:
        pass
