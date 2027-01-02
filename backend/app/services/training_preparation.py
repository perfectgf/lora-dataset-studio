"""Local training prerequisites and resource warnings. No dataset, model or GPU is loaded."""
import os
from pathlib import Path

from .. import config as cfg

_ANIMA_IMPORTS = (
    'from diffusers import AnimaAutoBlocks, AnimaModularPipeline\n'
    'from diffusers.modular_pipelines import SequentialPipelineBlocks\n'
    'from diffusers.modular_pipelines.anima.modular_blocks_anima import '
    'AnimaCoreDenoiseStep, AnimaDecodeStep'
)


def anima_problem():
    """A checkout can have the Anima arch while its Python still lacks the pipeline."""
    from .. import capabilities
    root = cfg.aitoolkit_path('dir')
    python = cfg.aitoolkit_path('venv_python')
    if not root or not python or not Path(python).is_file():
        return None  # The existing interpreter and arch guards handle these cases.
    extension = Path(root) / 'extensions_built_in' / 'diffusion_models' / 'anima' / 'anima.py'
    try:
        source = extension.read_text(encoding='utf-8', errors='replace')
    except OSError:
        return None
    # Do not impose this checkout's requirements on a different Anima implementation.
    if not all(name in source for name in ('AnimaAutoBlocks', 'AnimaModularPipeline',
                                           'SequentialPipelineBlocks', 'AnimaCoreDenoiseStep',
                                           'AnimaDecodeStep')):
        return None
    state = capabilities._cached_import_state('aitoolkit_anima', str(python), _ANIMA_IMPORTS)
    if state is not False or capabilities._torch_import_state(str(python)) is not True:
        return None
    return ('Anima requires a compatible Diffusers installation. The selected AI Toolkit Python '
            'could not import the Anima pipeline. Check the interpreter in Settings → Local tools, '
            'then update the dependencies from that AI Toolkit checkout’s requirements.txt '
            'in the same environment and recheck Setup.')


def windows_low_memory():
    """Use Windows' own low-memory signal. It is advisory and never blocks training."""
    if os.name != 'nt':
        return False
    import ctypes
    from ctypes import wintypes
    try:
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        create = kernel.CreateMemoryResourceNotification
        create.argtypes, create.restype = [ctypes.c_int], wintypes.HANDLE
        query = kernel.QueryMemoryResourceNotification
        query.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)]
        query.restype = wintypes.BOOL
        close = kernel.CloseHandle
        close.argtypes, close.restype = [wintypes.HANDLE], wintypes.BOOL
        handle = create(0)  # LowMemoryResourceNotification
        if not handle:
            return False
        try:
            low = wintypes.BOOL()
            return bool(query(handle, ctypes.byref(low)) and low.value)
        finally:
            close(handle)
    except (OSError, AttributeError):
        return False  # No signal available, so no warning.
