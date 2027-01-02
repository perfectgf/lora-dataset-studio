"""Why a LOCAL ai-toolkit run died, as one cause from a closed list.

The failure panel already quotes the log line that explains a crash
(`training_diagnostics.extract_error_excerpt`). Under it, every crash without a
proven verdict got the same "common first-run causes" guess (missing packages,
model still downloading, Hugging Face token) — wrong for a run that ran out of
memory, filled a disk or was killed, and it sent people to reinstall. The opt-in
statistics fared no better: every non-zero exit was `training_process_failed`.

`classify` names the cause for both readers: a plain title and what to do for
the person, a reason from `usage_statistics.TRAINING_CRASH_REASONS` for the
statistics, never any text of the log. Pure (log text and exit code in, verdict
out), so it is testable with plain strings.

It reads only what the process itself marked as fatal: from ai-toolkit's last
"Error running job:" line (run.py prints the exception that ended the job, then
re-raises it) to the end of the log, or else from the last traceback when the
exit code is an ordinary one. A signal or a Windows crash code with no such line
means the run died without a Python exception — killed by the system or crashed
natively — and the exit code says how. Anything else stays None, which the
caller reports as `training_process_failed`: unknown is never dressed up as a
cause.
"""
import re

from .training_diagnostics import gated_repo_verdict, hf_transfer_verdict

_FATAL_MARK = 'error running job:'
_TRACEBACK_MARK = 'traceback (most recent call last)'
# Lines read at the end of a log that holds no traceback: enough for the
# message a native library prints before aborting.
_NATIVE_TAIL_LINES = 15

# Ordered: the first rule that matches the fatal text wins. A CUDA "out of
# memory" is a memory problem before it is a CUDA one, a full disk explains a
# download that failed, and a missing package is named before the CUDA error it
# may cause.
_RULES = (
    ('training_gpu_out_of_memory', re.compile(
        r'CUDA out of memory|OutOfMemoryError|OOM during training step|'
        r'CUDA error: out of memory|HIP out of memory|MPS backend out of memory|'
        r'CUBLAS_STATUS_ALLOC_FAILED|cudaErrorMemoryAllocation', re.IGNORECASE)),
    ('training_ram_out_of_memory', re.compile(
        r'\bMemoryError\b|DefaultCPUAllocator|alloc_cpu\.cpp|Unable to allocate|'
        r'not enough (?:virtual )?memory resources|(?:os error|WinError) (?:8|14)\b|'
        r'std::bad_alloc|\bbad allocation\b|paging file is too small|'
        r'(?:os error|WinError) 1455\b|Cannot allocate memory|\[Errno 12\]', re.IGNORECASE)),
    ('training_disk_full', re.compile(
        r'No space left on device|\[Errno 28\]|os error 28\b|StorageFull|'
        r'not enough space on the disk|(?:os error|WinError) 112\b|'
        r'Disk quota exceeded|\[Errno 122\]', re.IGNORECASE)),
    ('training_model_file_damaged', re.compile(
        r'SafetensorError|Error while deserializing header|MetadataIncompleteBuffer|'
        r'HeaderTooLarge|incomplete metadata|file not fully covered|'
        r'PytorchStreamReader failed|invalid load key|Consistency check failed|'
        r'does not appear to have a file named|Error no file named', re.IGNORECASE)),
    ('training_model_download_failed', re.compile(
        r'LocalEntryNotFoundError|cannot find the requested files in the local cache|'
        r"couldn't connect to 'https://huggingface\.co'|HfHubHTTPError|"
        r'\bConnectionError\b|ConnectTimeout|ReadTimeout|IncompleteRead|'
        r'ChunkedEncodingError|Max retries exceeded|Temporary failure in name resolution|'
        r'Name or service not known|getaddrinfo failed|Connection reset by peer|'
        r'Connection aborted|RemoteDisconnected|SSLError|CERTIFICATE_VERIFY_FAILED|'
        r'\b50[234] Server Error\b', re.IGNORECASE)),
    ('training_dependency_missing', re.compile(
        r'ModuleNotFoundError|No module named|\bImportError\b|cannot import name|'
        r'Diffusers is out of date|requires the SentencePiece library|'
        r'DLL load failed|cannot open shared object file|WinError 126\b|'
        r'undefined symbol|requires the [\w.-]+ library but it was not found', re.IGNORECASE)),
    ('training_gpu_error', re.compile(
        r'no kernel image is available|CUDA driver version is insufficient|'
        r'Found no NVIDIA driver|NVIDIA driver on your system is too old|'
        r'Torch not compiled with CUDA enabled|No CUDA GPUs are available|'
        r'CUDA unknown error|CUDA error|cudaError|AcceleratorError|CUDNN_STATUS_|'
        r'cuDNN error|CUBLAS_STATUS_|unspecified launch failure|illegal memory access|'
        r'device-side assert|HIP error', re.IGNORECASE)),
)

# Memory and disk come before the two Hugging Face verdicts below.
_RESOURCE_REASONS = ('training_gpu_out_of_memory', 'training_ram_out_of_memory',
                     'training_disk_full')

# The only causes read off the tail of a log WITHOUT a traceback: what a native
# library prints just before it aborts. Anything else there is an earlier line
# the run survived — bitsandbytes prints "No module named 'kernels'" at every
# start on some installs, and ai-toolkit's "OOM during training step, skipping
# batch" banner is a step it skipped and carried on from.
_NATIVE_ABORT = (
    ('training_gpu_out_of_memory', re.compile(
        r'CUDA out of memory|CUDA error: out of memory|cudaErrorMemoryAllocation|'
        r'CUBLAS_STATUS_ALLOC_FAILED', re.IGNORECASE)),
    ('training_ram_out_of_memory', re.compile(
        r'std::bad_alloc|\bbad allocation\b|Cannot allocate memory|'
        r'paging file is too small|(?:os error|WinError) 1455\b', re.IGNORECASE)),
    ('training_disk_full', re.compile(
        r'No space left on device|not enough space on the disk', re.IGNORECASE)),
)

# Windows ends a crashed process with an NTSTATUS. These two are an allocation
# that failed, i.e. memory; the others are crashes with no cause attached.
_NT_RAM = {0xC0000017: 'STATUS_NO_MEMORY', 0xC000012D: 'STATUS_COMMITMENT_LIMIT'}
_SIGKILL = 9
_SIGTERM = 15

_RAM_STEPS = (
    'Close other programs, keep Quantise base model, Quantise text encoder and '
    'Low-VRAM loading ticked in Advanced options, and give the system more virtual '
    'memory: on Windows a system-managed page file with free space on its drive, on '
    'Linux a swap file. Then Train again.')
_CRASH_STEPS = (
    'Restart the computer, update the GPU driver, then Train again; if it happens '
    'again at the same point, open training.log and ask for help with its last lines.')

_TEXT = {
    'training_gpu_out_of_memory': (
        'The graphics card ran out of memory (VRAM)',
        'Training needed more GPU memory than was free. In Advanced options, lower the '
        'Resolution ("768 only (low VRAM)") and keep Quantise base model, Quantise text '
        'encoder and Low-VRAM loading ticked; close other programs that use the GPU (a '
        'game, an image generation, a browser with many tabs); then Train again. If it '
        'still runs out, this GPU is too small for these settings: train this LoRA on a '
        'cloud GPU instead.'),
    'training_ram_out_of_memory': (
        'The computer ran out of memory (RAM)',
        'Loading or training the model needed more system memory than was available. '
        + _RAM_STEPS),
    'training_disk_full': (
        'A disk is full',
        'ai-toolkit could not write a file because a drive has no space left. Free space '
        'on the drives that hold the AI Toolkit folder, its output folder and the Hugging '
        'Face model cache (Settings ▸ Local tools shows where they are), then Train again.'),
    'training_model_file_damaged': (
        'A model file is incomplete or damaged',
        'A model file could not be read — usually a download that was cut off, or a custom '
        'checkpoint that is not complete. The error above names the file: delete it (for a '
        'download, its folder in the Hugging Face cache) so it is fetched again, then Train '
        'again.'),
    'training_model_download_failed': (
        'The model download from Hugging Face failed',
        'ai-toolkit could not download the base model: the connection dropped, timed out or '
        'Hugging Face did not answer. Check the internet connection and the free space of '
        'the drive that holds the Hugging Face cache, then Train again. Files that finished '
        'downloading are kept.'),
    'training_model_access_denied': (
        'Hugging Face refused the model download',
        'This base model is gated: LDS needs a Hugging Face token from an account that '
        'accepted the model\'s licence on its Hugging Face page. Then Train again.'),
    'training_dependency_missing': (
        'ai-toolkit\'s Python environment is missing a package or has a broken one',
        'ai-toolkit could not import something it needs, so the problem is its '
        'installation, not your dataset. Repair the packages of the ai-toolkit venv (the '
        'command below, when shown, does it), then Train again.'),
    'training_gpu_error': (
        'The GPU driver or CUDA failed',
        'ai-toolkit hit a CUDA error, not a problem with your dataset. Restart the computer, '
        'update the NVIDIA driver, then Train again. If the error says "no kernel image" or '
        'that the driver is too old, PyTorch in the ai-toolkit venv does not match this GPU '
        'or driver: the Test button in Settings ▸ Local tools names the fix.'),
}


def _lines(log_text):
    """tqdm rewrites its bar with \\r: treat it as a line break."""
    text = str(log_text or '').replace('\r\n', '\n').replace('\r', '\n')
    return [line for line in text.split('\n') if line.strip()]


def _last_index(lines, marker):
    start = None
    for i, line in enumerate(lines):
        if marker in line.lower():
            start = i
    return start


def _fatal_start(lines, ended):
    """Where the part of the log that reports the fatal exception starts, or
    None. ai-toolkit's own "Error running job:" report decides, even when the
    interpreter then crashed on its way out. Without one, a signal or a Windows
    crash code (`ended`) means no exception ended the run: a traceback above it
    is one the run survived (a reader thread, a caught download retry)."""
    start = _last_index(lines, _FATAL_MARK)
    if start is None and ended is None:
        start = _last_index(lines, _TRACEBACK_MARK)
    return start


def _match(text, reasons=None):
    for reason, pattern in _RULES:
        if (reasons is None or reason in reasons) and pattern.search(text):
            return reason
    return None


def _verdict(reason, title=None, message=None):
    default_title, default_message = _TEXT.get(reason, ('', ''))
    return {'reason': reason, 'title': title or default_title,
            'message': message or default_message}


def _ended_without_exception(rc):
    """A verdict from the exit code alone, for a process that reported no
    exception: a POSIX signal (negative code, or 128+N through a shell) or a
    Windows crash NTSTATUS. None for an ordinary exit code."""
    if not isinstance(rc, int) or isinstance(rc, bool):
        return None
    # subprocess reports a POSIX signal as -N; Windows exit codes are unsigned.
    signal = -rc if -65 < rc < 0 else rc - 128 if 128 < rc < 160 else None
    if signal is None:
        unsigned = rc & 0xFFFFFFFF
        if unsigned < 0xC0000000:
            return None
        code = f'Windows code 0x{unsigned:08X}'
        if unsigned == 0xC000013A:  # STATUS_CONTROL_C_EXIT
            return _verdict('training_process_killed', 'Windows reported an interruption',
                            f'The training process received a console interrupt ({code}). '
                            'Keep the training session open. Check saved checkpoints before retrying.')
        if unsigned == 0xC0000135:  # STATUS_DLL_NOT_FOUND
            return _verdict('training_dependency_missing', 'A required Windows library was not found',
                            f'Windows could not load a required DLL ({code}). Check AI Toolkit Python '
                            'under Settings → Local tools and repair its dependencies.')
        if unsigned in _NT_RAM:
            return _verdict('training_ram_out_of_memory', message=(
                f'Windows stopped ai-toolkit\'s Python ({code}, {_NT_RAM[unsigned]}): a '
                'memory allocation failed. ' + _RAM_STEPS))
        return _verdict('training_process_killed',
                        'The training process crashed without an error message',
                        f'ai-toolkit\'s Python stopped abruptly ({code}) and wrote no error. '
                        'GPU driver faults and memory running out end a run this way. '
                        + _CRASH_STEPS)
    if signal == _SIGTERM:
        return _verdict('training_process_killed', 'The training process was told to stop', (
            'ai-toolkit received signal 15 (a stop request, a shutdown, a logout) and wrote '
            'no error. Train again; saved checkpoints are kept.'))
    if signal == _SIGKILL:
        return _verdict('training_process_killed', 'The system killed the training process', (
            'ai-toolkit was killed (signal 9) without reporting an error. On Linux this is '
            'almost always the out-of-memory killer: the computer ran out of RAM while '
            'loading or training the model. ' + _RAM_STEPS + ' `journalctl -k | grep -i '
            '"killed process"` shows whether that is what happened.'))
    return _verdict('training_process_killed',
                    'The training process crashed without an error message',
                    f'ai-toolkit\'s Python ended on signal {signal} and wrote no error. '
                    + _CRASH_STEPS)


def classify(log_text, rc) -> dict | None:
    """{'reason', 'title', 'message'} for a run that exited with `rc`, or None
    when the log and the exit code prove no cause. `reason` is a member of
    usage_statistics.TRAINING_CRASH_REASONS. The title and message are fixed
    sentences, never text copied from the log."""
    if rc in (0, None):
        return None
    lines = _lines(log_text)
    ended = _ended_without_exception(rc)
    start = _fatal_start(lines, ended)
    if start is None:
        tail = '\n'.join(lines[-_NATIVE_TAIL_LINES:])
        for reason, pattern in _NATIVE_ABORT:
            if pattern.search(tail):
                return _verdict(reason)
        return ended
    region = '\n'.join(lines[start:])
    reason = _match(region, _RESOURCE_REASONS)
    if reason:
        return _verdict(reason)
    if 'Diffusers is out of date' in region and 'AnimaModularPipeline' in region:
        return _verdict('training_dependency_missing', 'Anima pipeline unavailable',
                        'Check the AI Toolkit interpreter in Settings → Local tools and update its '
                        'dependencies from the requirements.txt in your AI Toolkit folder.')
    # The two Hugging Face verdicts the panel already explains in full, before
    # the generic rules: a refused or accelerated download is neither a missing
    # package nor a plain network fault.
    if gated_repo_verdict(region):
        return _verdict('training_model_access_denied')
    if hf_transfer_verdict(region):
        return _verdict('training_model_download_failed')
    reason = _match(region)
    return _verdict(reason) if reason else None


# What a run was doing when it died, for the statistics' failure_stage, which
# documents "the last observed phase" yet was always `training` for a local run,
# even one that never got past its download. Read backwards from the fatal
# report: the first progress line or status ai-toolkit printed decides. The
# step bar is named after the job (`lora_<trigger>`, every LDS LoRA config).
_PHASES = (
    ('training', re.compile(r'^lora_[^:|]{0,120}:\s*\d{1,3}%\||\bloss: ', re.IGNORECASE)),
    ('generation', re.compile(r'Generating (?:baseline )?samples|Generating images',
                              re.IGNORECASE)),
    ('downloading', re.compile(r'Fetching \d+ files|\bDownloading\b|\d\s*[kKMGT]?B/s\]')),
    ('preparation', re.compile(r'\bLoading\b|\bQuantizing\b|\bCaching\b|Making pipe|'
                               r'Preparing Model|Model Loaded|Text Encoder', re.IGNORECASE)),
)
PHASES = tuple(name for name, _ in _PHASES)


def phase(log_text, rc) -> str:
    """'downloading', 'preparation', 'generation' or 'training': the last phase
    the log shows before its fatal report. A run that printed none of them died
    while starting, which is preparation."""
    lines = _lines(log_text)
    start = _fatal_start(lines, _ended_without_exception(rc))
    for line in reversed(lines[:start]):
        for name, pattern in _PHASES:
            if pattern.search(line):
                return name
    return 'preparation'
