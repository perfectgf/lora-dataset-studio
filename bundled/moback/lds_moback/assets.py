"""Plan only the selected precision. Large downloads belong to the LDS Setup workers."""
import hashlib
import math
import shutil
import tempfile
from functools import lru_cache
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from lds_sdk import config, local_render, models
from lds_sdk.video_host import ffmpeg_tools
from lds_sdk.video_host.comfyui import fetch_node_info

from . import preserve
from .catalog import DOWNLOADS, FOLDERS, QWEN, SUPPORT, TURBO
from .workflow import CUSTOM, NATIVE, PRECISIONS, Unavailable

NODE = 'moback_nodes'
CONFIG = 'moback_support'
LOADER = 'MoBackSingleFileLoader'
LABEL = {NODE: 'ComfyUI-MoBack', CONFIG: 'Tokenizer and configuration',
         'moback_query': 'MoBack queries', 'moback_qwen': 'Qwen3-VL-8B-Instruct',
         'moback_vae': 'Wan 2.1 VAE'}
for precision in PRECISIONS:
    for noise in ('high', 'low'):
        LABEL[f'moback_{noise}_{precision}'] = f'{precision.upper()} · {noise} noise'


# Opt-in repairs are separate actions so the default host download can never
# replace a usable local variant. A split model is repaired one shard at a time.
REPAIRS = {f'{action}_preserve_{index}': (action, item)
           for action, files in DOWNLOADS.items() for index, item in enumerate(files, start=1)}
LABEL.update({key: 'Keep a backup and replace ' + item.name for key, (_, item) in REPAIRS.items()})


def _base():
    resolved = local_render.resolve_comfyui_base(config.get('comfyui.base_dir') or '')
    return Path(resolved['resolved']) if resolved['valid'] else None


@lru_cache(maxsize=128)
def _digest(path, size, modified_ns):
    # Only small configuration and tokenizer files enter this cache.
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _valid(path, item):
    try:
        info = path.stat()
        if info.st_size != item.size or not path.is_file():
            return False
        if item in SUPPORT:
            return _digest(path, info.st_size, info.st_mtime_ns) == item.sha
        return bool(models.validate_model_file(str(path)).get('ok'))
    except OSError:
        return False


def _folders(repo):
    category, name = FOLDERS[repo]
    for kind in ((category, 'LLM') if repo == QWEN else (category,)):
        for path in models.search_roots(kind):
            yield Path(path) / name


def _folder(repo, base):
    """The loader resolves a folder, never a mixture of shards from different roots."""
    marker = 'video_preprocessor_config.json' if repo == QWEN else 'query_contract.json'
    target = base / 'models' / Path(*FOLDERS[repo])
    for path in _folders(repo):
        if (path / marker).is_file():
            return path
    return target


def _support_missing(base):
    folders = {repo: _folder(repo, base) for repo in (TURBO, QWEN)}
    return [item for item in SUPPORT if not _valid(folders[item.repo] / item.name, item)]


def _prepare_support(log):
    """LDS's weights validator only accepts binary headers. Handle the small text files here."""
    base = _base()
    if not base:
        raise Unavailable('Choose a local ComfyUI folder first.')
    for item in _support_missing(base):
        if _base() != base:
            raise Unavailable('The ComfyUI folder changed. Recheck MoBack.')
        dest = base / 'models' / Path(*item.dest)
        if _folder(item.repo, base).resolve() != dest.parent.resolve():
            raise Unavailable(f'Complete the external {dest.parent.name} folder first. See the MoBack setup guide.')
        if not dest.resolve().is_relative_to((base / 'models').resolve()):
            raise Unavailable('Check the model folder links in Local tools.')
        log(f'Preparing {item.name}')
        part = None
        try:
            with urlopen(item.url, timeout=60) as response:
                data = response.read(item.size + 1)
            if len(data) != item.size or hashlib.sha256(data).hexdigest() != item.sha:
                raise Unavailable(f'Cannot verify {item.name}. Retry preparation.')
            dest.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as handle:
                part = Path(handle.name)
                handle.write(data)
            if _base() != base:
                raise Unavailable('The ComfyUI folder changed. Recheck MoBack.')
            part.replace(dest)
        except (URLError, OSError) as exc:
            raise Unavailable(f'Could not install {item.name}. Check the connection and free space.') from exc
        finally:
            if part:
                part.unlink(missing_ok=True)
    return 0


def _extra(repo):
    # The host appends the folder and filename. A partial set outside the default
    # root must not cause a new, incomplete primary installation.
    base = _base()
    if not base:
        return []
    folder = _folder(repo, base)
    required = DOWNLOADS['moback_query' if repo == TURBO else 'moback_qwen']
    if all(_valid(folder / item.name, item) for item in required):
        return [str(folder.parent)]
    return []


def _primary(item):
    base = _base()
    return base / 'models' / Path(*item.dest) if base else None


def _installed_weight(item):
    path = _primary(item)
    return bool(path and _valid(path, item))


def _repairs(base, missing, external):
    repairs = {}
    for key, (action, item) in REPAIRS.items():
        if action not in missing:
            continue
        target = base / 'models' / Path(*item.dest)
        if preserve.variant(target, item.size):
            if preserve.local_file(base.resolve(), target):
                repairs[key] = item.size
            else:
                external.append(target.name)
    return repairs


def register(ctx):
    ctx.register_node_pack(NODE)
    ctx.register_install_action(CONFIG, label=LABEL[CONFIG],
                                run=_prepare_support,
                                verify=lambda: bool(_base() and not _support_missing(_base())))
    for action, files in DOWNLOADS.items():
        first, *companions = files
        extras = {}
        if action in ('moback_query', 'moback_qwen'):
            extras = {'extra_roots': lambda repo=first.repo: _extra(repo),
                      'complete': lambda repo=first.repo: bool(_extra(repo))}
        ctx.register_model_download(action, **first.spec(),
                                    min_free_gb=math.ceil(first.size / 1024 ** 3) + 1,
                                    companions=tuple(item.spec() for item in companions), **extras)
    for action, (_, item) in REPAIRS.items():
        def repair(log, item=item):
            return preserve.replace(log, resolve=lambda: _primary(item), url=item.url,
                                    size=item.size, sha=item.sha, verify=lambda: _installed_weight(item))

        ctx.register_install_action(action, label=LABEL[action], run=repair,
                                    verify=lambda item=item: _installed_weight(item))
    ctx.register_probe('moback', probe)


def _values(info, name):
    spec = (info or {}).get('input', {}).get('required', {}).get(name, [])
    if spec and isinstance(spec[0], list):
        return spec[0]
    if len(spec) > 1 and isinstance(spec[1], dict):
        return spec[1].get('options', [])
    return []


def _loader_values(info, found):
    """Use exactly the ComfyUI names, including its Windows path separators."""
    result = {}
    for key, name in found.items():
        match = next((value for value in _values(info, key) if isinstance(value, str)
                      and value.replace('\\', '/') == name.replace('\\', '/')), None)
        if match is None:
            return None
        result[key] = match
    return result


def _experts():
    wanted = {files[0].name: (key, files[0]) for key, files in DOWNLOADS.items()
              if key.startswith(('moback_low_', 'moback_high_'))}
    found = {}
    for category in ('moback', 'diffusion_models'):
        for name, path in models.list_models(category):
            entry = wanted.get(Path(path).name)
            if entry and entry[0] not in found and _valid(Path(path), entry[1]):
                found[entry[0]] = f'{category}/{name}'
    return found


def _free_space(base):
    models_dir = base / 'models'
    try:
        return shutil.disk_usage(models_dir if models_dir.is_dir() else base).free
    except OSError:
        return None


def _vae(item):
    for name, path in models.list_models('vae'):
        path = Path(path)
        if path.name == item.name and _valid(path, item):
            return name
        if path.name == 'Wan2.1_VAE.pth' and path.is_file() and path.stat().st_size == 507_609_880:
            return name
    return None


def _installed(base):
    nodes = base / 'custom_nodes'
    if not nodes.is_dir():
        return False
    return any('moback' in entry.name.lower() and (entry / 'nodes.py').is_file()
               and (entry / '__init__.py').is_file() for entry in nodes.iterdir())


def _inventory(base, precision, experts):
    """Loader names, remaining bytes by action, and external folders needing attention."""
    found, missing, external = {}, {}, []
    for repo, action, field in ((TURBO, 'moback_query', 'query_conditioner'),
                                (QWEN, 'moback_qwen', 'qwen3_vl')):
        folder = _folder(repo, base)
        found[field] = folder.name
        required = DOWNLOADS[action]
        absent = [item for item in required if not _valid(folder / item.name, item)]
        support = [item for item in SUPPORT if item.repo == repo and not _valid(folder / item.name, item)]
        if (absent or support) and folder.resolve() != (base / 'models' / Path(*FOLDERS[repo])).resolve():
            external.append(folder.name)
        if absent:
            missing[action] = sum(item.size for item in absent)
        if support:
            missing[CONFIG] = missing.get(CONFIG, 0) + sum(item.size for item in support)
    for noise in ('high', 'low'):
        action = f'moback_{noise}_{precision}'
        item = DOWNLOADS[action][0]
        name = experts.get(action)
        if name:
            found[f'{noise}_noise_model'] = name
        else:
            missing[action] = item.size
    vae = DOWNLOADS['moback_vae'][0]
    name = _vae(vae)
    if name:
        found['vae'] = name
    else:
        missing['moback_vae'] = vae.size
    return found, missing, external


def inspect(precision=None, *, live=True):
    base = _base()
    configured = bool(base and config.comfyui_dir('input') and config.comfyui_dir('output'))
    experts = _experts() if base else {}
    available = [p for p in PRECISIONS if all(f'moback_{level}_{p}' in experts for level in ('high', 'low'))]
    precision = precision or next(iter(available), 'fp8')
    classes = local_render.fetch_object_info_classes() if configured and (live or available) else None
    loaded = set(classes or ())
    missing_nodes = sorted(CUSTOM - loaded)
    installed = bool(base and (_installed(base) or not missing_nodes))
    found, missing, external = _inventory(base, precision, experts) if base else ({}, {}, [])
    repairs = _repairs(base, missing, external) if base else {}
    if repairs:
        # Keep consent to replacing a variant distinct from the ordinary model batch.
        missing = repairs
    if base and not installed:
        missing = {NODE: 0, **missing}
    actions = [{'id': key, 'name': LABEL[key], 'bytes': size} for key, size in missing.items()]
    ffmpeg = bool(ffmpeg_tools.ffmpeg_ready().get('ok'))
    loader = None
    if not configured:
        hint = 'Choose your local ComfyUI folder in Local tools.'
    elif external:
        hint = 'Complete the existing external folder first. ' + ', '.join(external)
    elif repairs:
        hint = ('A different revision uses the expected file name. Keep a backup in '
                'ComfyUI/lds-model-backups and replace it before preparing the remaining files.')
    elif not installed:
        hint = 'Prepare the official nodes and the missing models, then restart ComfyUI when idle.'
    elif not live and not available:
        hint = 'Prepare the missing model files for this precision.'
    elif classes is None:
        hint = 'Start ComfyUI and check the connection in Local tools.'
    elif missing_nodes:
        hint = 'Restart ComfyUI when idle. If MoBack still does not load, check its dependencies.'
    elif NATIVE - loaded:
        hint = 'Update ComfyUI for the required video and image nodes, then restart it when idle.'
    elif missing:
        hint = 'Prepare the missing model files for this precision.'
    elif not ffmpeg:
        hint = 'Install ffmpeg and recheck MoBack.'
    elif live:
        loader = _loader_values(fetch_node_info(LOADER, timeout=5), found)
        hint = '' if loader else 'ComfyUI has not listed all the models. Restart it when idle and recheck.'
    else:
        hint = ''
    target_id = hashlib.sha256(str(base).encode()).hexdigest()[:16]
    return {'ok': not hint, 'detail': hint, 'configured': configured, 'precision': precision, 'target_id': target_id,
            'installed': installed, 'reachable': classes is not None, 'ffmpeg': ffmpeg,
            'needs_restart': installed and bool(missing_nodes), 'external': external,
            'actions': actions, 'preserve': bool(repairs), 'bytes': sum(missing.values()), 'available': available,
            'free_bytes': _free_space(base) if base and live and missing else None}, loader


def probe():
    # The Studio rechecks live loader choices before enqueueing.
    status, _ = inspect(live=False)
    return status


def require(precision):
    status, loader = inspect(precision)
    if not status['ok'] or not loader:
        raise Unavailable(status['detail'] or 'Recheck the MoBack models.')
    return loader
