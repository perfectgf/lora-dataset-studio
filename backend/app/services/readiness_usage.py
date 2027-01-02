"""What still stands between a person and a first image or training, for the opt-in
statistics: the five Setup steps, and whether the Studio page can generate.

Read off answers LDS just gave to a page. Nothing here probes ComfyUI, a model or the
disk again, and UsageStatistics.observe reports a state only on a day its page is used.
"""
import logging

from ..usage_statistics import current, operation_context

logger = logging.getLogger(__name__)
_READY = ('ready', 'none')
_QUALITY_TOOLS = ('face_scoring', 'masks', 'watermark_inpaint', 'bank_scoring')


def comfyui_reason(status):
    """Why ComfyUI did not answer, from the status capabilities.probe_comfyui publishes."""
    return {'unconfigured': 'comfyui_not_configured',
            'slow': 'comfyui_slow'}.get(status, 'comfyui_unreachable')


def _connection(caps):
    comfy = caps.get('comfyui') or {}
    return _READY if comfy.get('reachable') else ('blocked', comfyui_reason(comfy.get('status')))


def _images(caps):
    from ..engines import recommended_ids
    engines = caps.get('engines') or {}
    return (_READY if any(engines.get(name) for name in recommended_ids())
            else ('blocked', 'image_engine_missing'))


def _comfyui(caps):
    comfy = caps.get('comfyui') or {}
    if not comfy.get('reachable'):
        return ('skipped', 'none') if comfy.get('skipped') else _connection(caps)
    if (caps.get('engines') or {}).get('klein'):
        return _READY
    if not comfy.get('dir_valid'):
        return 'blocked', 'comfyui_folder_invalid'
    if comfy.get('klein_unsupported_enums'):
        return 'blocked', 'comfyui_nodes_missing'
    if any(item.get('blocking') for item in comfy.get('klein_invalid') or ()):
        return 'blocked', 'image_model_damaged'
    return 'blocked', 'image_model_missing'


def _vision(caps):
    lmstudio = (caps.get('local_llm') or {}).get('provider') == 'lmstudio'
    engine = caps.get('lmstudio' if lmstudio else 'ollama') or {}
    if engine.get('reachable'):
        return (_READY if engine.get('model_ready' if lmstudio else 'vision_model_ready')
                else ('blocked', 'vision_model_missing'))
    if (caps.get('ollama') or {}).get('skipped'):   # Stored there for either provider.
        return 'skipped', 'none'
    return 'blocked', 'vision_engine_stopped' if engine.get('installed') else 'vision_engine_missing'


def _quality(caps):
    return (_READY if all(caps.get(name) for name in _QUALITY_TOOLS)
            else ('blocked', 'quality_tools_missing'))


def _trainer(caps):
    trainer = caps.get('aitoolkit') or {}
    if trainer.get('valid'):
        return _READY
    return 'blocked', 'training_toolkit_python' if trainer.get('dir_valid') else 'training_toolkit_missing'


_STATES = (('setup', 'step_images', _images), ('setup', 'step_comfyui', _comfyui),
           ('setup', 'step_vision', _vision), ('setup', 'step_quality', _quality),
           ('setup', 'step_trainer', _trainer), ('studio', 'comfyui', _connection))


def _observe(feature, action, verdict, context=None):
    service = current()
    if service is not None:
        service.observe(feature, action, *verdict, context=context)


def capabilities_seen(caps):
    """The Setup steps and ComfyUI, as the page that asked for `caps` shows them."""
    try:
        for feature, action, state in _STATES:
            _observe(feature, action, state(caps))
    except Exception:
        logger.debug('capabilities not observed', exc_info=True)


def trainer_plan_seen(plan):
    """Whether AI Toolkit could be installed here: its dry run, shown before any click."""
    try:
        if plan['state'] == 'ready':
            _observe('setup', 'install_trainer', _READY)
        elif plan['state'] in ('blocked', 'unsupported'):
            _observe('setup', 'install_trainer', ('blocked', plan['cause']))
    except Exception:
        logger.debug('AI Toolkit plan not observed', exc_info=True)


def missing_reason(*, files, invalid, nodes):
    if files:
        return 'image_model_missing'
    if invalid:
        return 'image_model_damaged'
    return 'comfyui_nodes_missing' if nodes else 'none'


def studio_models_seen(readiness):
    """Whether the files and nodes a model family needs are in place. Without its files the
    Studio's Generate button stays off, so no request would ever tell."""
    if not isinstance(readiness, dict):
        return      # SDXL and Krea publish no verdict before a launch.
    try:
        bad_setting = readiness.get('config_error') or readiness.get('pin_warnings')
        reason = 'image_model_setting_invalid' if bad_setting else missing_reason(
            files=readiness.get('missing_assets'), invalid=readiness.get('invalid_assets'),
            nodes=readiness.get('missing_nodes'))
        _observe('studio', 'models', _READY if reason == 'none' else ('blocked', reason),
                 operation_context(execution='local', model_family=readiness.get('family')))
    except Exception:
        logger.debug('Studio models not observed', exc_info=True)
