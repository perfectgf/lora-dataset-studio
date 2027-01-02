"""Use disposable dependencies and fake process outcomes, never a real training run."""
import sys
from types import SimpleNamespace

import pytest

from app import capabilities
from app.operation_errors import TrainingRefusal
from app.services import lora_training, training_crash, training_preparation


@pytest.mark.parametrize('imports', [True, False, None])
def test_anima_checks_selected_interpreter_and_only_blocks_a_proven_failure(tmp_path, monkeypatch, imports):
    module = tmp_path / 'extensions_built_in' / 'diffusion_models' / 'anima' / 'anima.py'
    module.parent.mkdir(parents=True)
    module.write_text(training_preparation._ANIMA_IMPORTS, encoding='utf-8')
    paths = {'dir': tmp_path, 'venv_python': sys.executable}
    monkeypatch.setattr(training_preparation.cfg, 'aitoolkit_path', paths.get)
    monkeypatch.setattr(capabilities, '_torch_import_state', lambda python: True)

    def check(key, python, expression):
        assert key == 'aitoolkit_anima' and python == sys.executable
        assert 'AnimaModularPipeline' in expression
        return imports

    monkeypatch.setattr(capabilities, '_cached_import_state', check)
    if imports is False:
        with pytest.raises(TrainingRefusal, match='Anima requires a compatible Diffusers'):
            lora_training._check_local_training_access(None, 'anima', '', '')
    else:
        lora_training._check_local_training_access(None, 'anima', '', '')
    module.write_text('arch = "anima"', encoding='utf-8')
    assert training_preparation.anima_problem() is None


def test_krea_low_memory_is_advisory_and_local_only(monkeypatch):
    monkeypatch.setattr(lora_training, 'is_installed', lambda: True)
    monkeypatch.setattr(lora_training, 'free_disk_gb', lambda path: 1000)
    monkeypatch.setattr(lora_training, '_output_dir', lambda: 'output')
    monkeypatch.setattr(lora_training, '_aitoolkit_supports_krea', lambda: True)
    monkeypatch.setattr(lora_training, 'caption_form_mismatch', lambda *args: None)
    monkeypatch.setattr(training_preparation, 'windows_low_memory', lambda: True)
    for lane in ('local', 'cloud'):
        warnings, blockers, checks = [], [], []
        lora_training._pf_launch_refusals(
            SimpleNamespace(), 1, 'krea', 'Krea', lane, False, blockers, warnings,
            warnings.append, lambda key, label, status, *args, **kw: checks.append((key, status)))
        assert not blockers
        assert (('system_memory', 'warn') in checks) == (lane == 'local')


def test_windows_exit_and_anima_diagnostics_do_not_assign_an_unknown_failure():
    assert training_crash.classify('', 0xC0000135)['reason'] == 'training_dependency_missing'
    assert 'interrupt' in training_crash.classify('', 0xC000013A)['message']
    assert training_crash.classify('Error running job: Diffusers is out of date', 1)[
        'reason'] == 'training_dependency_missing'
    assert training_crash.classify('Error running job: unrecognised error', 1) is None
    assert training_crash.classify('', 0xC0000005)['reason'] == 'training_process_killed'
    assert training_crash.classify('Error running job: [WinError 8] not enough memory', 1)[
        'reason'] == 'training_ram_out_of_memory'
