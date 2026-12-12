"""A crashed local run names its cause from a closed list: in plain words for the
person, as a closed reason for the opt-in statistics, and never from a line the
run survived."""
import time

from flask import Flask
import pytest

from app.services import training_usage
from app.services.training_crash import classify
from app.usage_statistics import TRAINING_CRASH_REASONS, UsageStatistics


def _run_py_failure(exception_line, frames=('  File "toolkit/train.py", line 9, in run',),
                    bar=True):
    """What ai-toolkit's run.py leaves when an exception ends the job: its own
    'Error running job:' summary, the end banner, then the re-raised traceback."""
    message = exception_line.split(': ', 1)[-1]
    return '\n'.join([
        'Running 1 job',
        *(['lora_x:   1%|          | 12/3000 [00:41<2:41:12,  3.24s/it]\r'
           'lora_x:   1%|          | 13/3000 [00:44<2:40:01,  3.21s/it]'] if bar else []),
        f'Error running job: {message}',
        '========================================',
        'Result:', ' - 0 completed jobs', ' - 1 failure',
        '========================================',
        'Traceback (most recent call last):',
        '  File "run.py", line 135, in <module>',
        *frames,
        exception_line,
        '',
    ])


@pytest.mark.parametrize('log,rc,reason', [
    (_run_py_failure('torch.OutOfMemoryError: CUDA out of memory. Tried to allocate 2.00 GiB. '
                     'GPU 0 has a total capacity of 11.99 GiB of which 0 bytes is free.'),
     1, 'training_gpu_out_of_memory'),
    (_run_py_failure('RuntimeError: OOM during training step 3 times in a row, aborting training'),
     1, 'training_gpu_out_of_memory'),
    (_run_py_failure('OSError: The paging file is too small for this operation to complete. '
                     '(os error 1455)'), 1, 'training_ram_out_of_memory'),
    (_run_py_failure('RuntimeError: [enforce fail at alloc_cpu.cpp:117] data. DefaultCPUAllocator: '
                     'not enough memory: you tried to allocate 1073741824 bytes.'),
     1, 'training_ram_out_of_memory'),
    (_run_py_failure('OSError: [Errno 28] No space left on device'), 1, 'training_disk_full'),
    (_run_py_failure('safetensors_rust.SafetensorError: Error while deserializing header: '
                     'MetadataIncompleteBuffer'), 1, 'training_model_file_damaged'),
    (_run_py_failure("huggingface_hub.errors.LocalEntryNotFoundError: An error happened while "
                     "trying to locate the file on the Hub and we cannot find the requested "
                     "files in the local cache."), 1, 'training_model_download_failed'),
    (_run_py_failure('ImportError: DLL load failed while importing _C: The specified procedure '
                     'could not be found.'), 1, 'training_dependency_missing'),
    (_run_py_failure('RuntimeError: CUDA error: unspecified launch failure'), 1,
     'training_gpu_error'),
])
def test_the_fatal_exception_names_its_cause(log, rc, reason):
    verdict = classify(log, rc)
    assert verdict['reason'] == reason
    assert verdict['title'] and verdict['message']


def test_a_survived_warning_is_never_the_cause():
    """Real cloud log shape: bitsandbytes prints "No module named 'kernels'" at
    start, then CUDA itself fails. And a skipped OOM step followed by a full disk
    is a full disk."""
    cuda = ("Failed to load CPU gemm_4bit_forward from kernels-community: No module named "
            "'kernels'. Please make sure you already `pip install kernels`\n"
            + _run_py_failure('RuntimeError: CUDA unknown error - this may be due to an '
                              'incorrectly set up environment'))
    assert classify(cuda, 1)['reason'] == 'training_gpu_error'
    disk = ('# OOM during training step, skipping batch 1/3 #\n'
            + _run_py_failure('OSError: [Errno 28] No space left on device'))
    assert classify(disk, 1)['reason'] == 'training_disk_full'


def test_a_process_that_reported_no_exception_is_read_from_its_exit_code():
    startup = ("No module named 'kernels'\n# OOM during training step, skipping batch 1/3 #\n"
               'lora_x:   2%|          | 61/3000 [02:10<1:44:31,  2.13s/it]')
    killed = classify(startup, -9)
    assert killed['reason'] == 'training_process_killed'
    assert 'out-of-memory killer' in killed['message']
    assert classify(startup, 3221225477)['reason'] == 'training_process_killed'   # 0xC0000005
    assert classify(startup, 0xC0000017)['reason'] == 'training_ram_out_of_memory'
    assert classify(startup + "\nterminate called after throwing an instance of "
                    "'std::bad_alloc'", -6)['reason'] == 'training_ram_out_of_memory'
    # An ordinary exit code with nothing in the log proves nothing.
    assert classify(startup, 1) is None
    # A traceback the run survived (a reader thread at start, seen in real
    # Windows logs) does not hide the signal that ended it...
    survived = ('Exception in thread Thread-2 (_readerthread):\nTraceback (most recent call '
                "last):\nUnicodeDecodeError: 'utf-8' codec can't decode byte 0x82\n" + startup)
    assert classify(survived, -9)['reason'] == 'training_process_killed'
    # ...while ai-toolkit's own report of the fatal exception outweighs a crash
    # of the interpreter on its way out.
    oom = _run_py_failure('torch.OutOfMemoryError: CUDA out of memory')
    assert classify(oom, 3221225477)['reason'] == 'training_gpu_out_of_memory'


def test_unknown_stays_unknown_and_a_clean_exit_has_no_cause():
    template = _run_py_failure('jinja2.exceptions.TemplateError: Unexpected content type.')
    assert classify(template, 1) is None
    assert classify(_run_py_failure('torch.OutOfMemoryError: CUDA out of memory'), 0) is None
    assert classify('', 1) is None


def test_every_reason_is_in_the_statistics_vocabulary_and_no_log_text_leaks():
    logs = [
        (_run_py_failure('torch.OutOfMemoryError: CUDA out of memory. Tried to allocate '
                         '7777.77 MiB'), 1),
        (_run_py_failure('OSError: [Errno 28] No space left on device: /home/someone/x'), 1),
        ('', -9), ('', -15), ('', -11), ('', 3221226505),
    ]
    for log, rc in logs:
        verdict = classify(log, rc)
        assert verdict['reason'] in TRAINING_CRASH_REASONS
        assert '7777' not in verdict['message'] and 'someone' not in verdict['message']


@pytest.fixture
def stats(tmp_path):
    service = UsageStatistics(tmp_path, project_token='phc_' + 'test' * 12, start_worker=False)
    service.set_enabled(True)
    training_usage.register('crash-run', (service, service.consent_generation(),
                                          time.monotonic()), model_family='zimage')
    yield service
    training_usage.discard('crash-run')


def test_the_watcher_sends_the_cause_the_panel_shows(stats, tmp_path, monkeypatch):
    from app.services import lora_training as lt
    log = tmp_path / 'training.log'
    log.write_text(_run_py_failure('torch.OutOfMemoryError: CUDA out of memory. Tried to '
                                   'allocate 2.00 GiB.'), encoding='utf-8')

    class Proc:
        returncode = 1

        def wait(self):
            pass

    states = {}
    monkeypatch.setattr(lt.queue_manager, '_set_system_state',
                        lambda key, value, **_kw: states.update({key: value}))
    monkeypatch.setattr(lt, 'process_training_queue', lambda: None)
    monkeypatch.setattr(lt, '_STOPPED_RUN_TOKENS', set())
    lt._watch_training(Flask(__name__), Proc(), str(log), 7, usage_run_token='crash-run')
    event = stats._state['events'][-1]['properties']
    assert (event['result'], event['error_code'], event['error_reason'],
            event['failure_stage']) == (
        'failed', 'out_of_memory', 'training_gpu_out_of_memory', 'training')
    cause = states['training_error']['cause']
    assert cause['reason'] == 'training_gpu_out_of_memory'
    assert cause['title'] == 'The graphics card ran out of memory (VRAM)'
    assert 'graphics card ran out of memory' in lt.local_error_message(states['training_error'])


@pytest.mark.parametrize('cause,reason,code', [
    ('training_dependency_missing', 'training_dependency_missing', 'dependency_missing'),
    ('training_disk_full', 'training_disk_full', 'operation_failed'),
    ('not_a_reason', 'training_process_failed', 'operation_failed'),
    (None, 'training_process_failed', 'operation_failed'),
])
def test_only_a_closed_cause_reaches_the_statistics(stats, cause, reason, code):
    training_usage.finish('crash-run', 1, cause=cause)
    event = stats._state['events'][-1]['properties']
    assert (event['error_code'], event['error_reason']) == (code, reason)


def test_a_stop_stays_a_cancellation_whatever_the_log_says(stats):
    training_usage.cancelled('crash-run')
    training_usage.finish('crash-run', 1, cause='training_gpu_out_of_memory')
    event = stats._state['events'][-1]['properties']
    assert (event['result'], event['error_reason']) == ('cancelled', 'none')


_OOM = 'torch.OutOfMemoryError: CUDA out of memory'


@pytest.mark.parametrize('before,rc,expected', [
    ('Loading transformer\nFetching 3 files:  33%|###3      | 1/3 [01:49<03:39, 109.81s/it]\n',
     1, 'downloading'),
    ('Fetching 3 files: 100%|##########| 3/3 [01:50<00:00, 36.71s/it]\nLoading transformer\n'
     'Quantizing Transformer\n', 1, 'preparation'),
    ('Caching latents to disk: 100%|##########| 55/55\nGenerating baseline samples before '
     'training\nGenerating Samples:  12%|#2        | 1/8 [00:03<00:24,  3.57s/it]\n',
     1, 'generation'),
    ('Generating Samples: 100%|##########| 8/8\nLoading assistant lora\n'
     'lora_x:   0%|          | 0/3000 [00:00<?, ?it/s]\n', 1, 'training'),
    ('', 1, 'preparation'),
])
def test_the_phase_a_run_died_in_is_read_before_its_fatal_report(before, rc, expected):
    from app.services.training_crash import phase
    assert phase(before + _run_py_failure(_OOM, frames=(
        '  File "toolkit/data_loader.py", line 3, in Loading',), bar=False), rc) == expected


def test_a_killed_run_keeps_the_phase_it_was_in_past_a_survived_traceback():
    from app.services.training_crash import phase
    log = ('Traceback (most recent call last):\nUnicodeDecodeError: x\n'
           'lora_x:  40%|####      | 1200/3000 [40:00<1:00:00, 2.00s/it, lr: 1e-04 loss: 0.1]')
    assert phase(log, -9) == 'training'


def test_the_phases_are_failure_stages_the_receipt_accepts():
    from app.services.training_crash import PHASES
    from app.usage_statistics import FAILURE_STAGES
    assert set(PHASES) <= FAILURE_STAGES
    assert tuple(PHASES) == tuple(sorted(training_usage._CRASH_STAGES, key=PHASES.index))
    assert set(training_usage._CRASH_STAGES) == set(PHASES)
