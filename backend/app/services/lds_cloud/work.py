"""What a rented machine says of itself before the person stops or destroys it.

The computer that rented it reads this once a minute with the cloud profile
(``/api/cloud-machine/profile``) and shows the phrases as they are on its LDS Cloud page. They
carry counts and names of features only: never a title, a prompt or a path.
"""
import json

from ... import config as cfg
from ...models import ImageBank, VideoBank, VideoDataset, VideoTestClip

INSTALL_REPORT = 'cloud-provision.json'      # provision.sh writes it in the data folder at each start
_FAILED_STEPS = {
    'libgl': 'a system library for image analysis could not be installed',
    'requirements': 'some of the packages LDS needs could not be installed',
    'ollama': 'Ollama, which writes the automatic captions, could not be installed',
}


def _count(number, noun):
    return f'{number} {noun}' if number == 1 else f'{number} {noun}s'


def running():
    """The work in progress here, which Stop or Destroy would interrupt."""
    from ...job_queue import queue_manager
    from .. import bank_jobs, cloud_training, comfyui_restart, dataset_activity, lora_training
    from . import models
    training = cloud_training.training_activity()
    queued = len(lora_training.get_train_queue())
    found = (
        (training['local'], 'a LoRA training'),
        (queued, _count(queued, 'training') + ' in the queue'),
        (training['cloud'], _count(training['cloud'], 'training') + ' on other rented GPUs'),
        (queue_manager.has_comfyui_work(), 'a generation'),
        # The backup this computer asked for reserves each dataset while it reads it.
        (dataset_activity.live_kinds() - {'backup'}, 'a task on a dataset'),
        (bank_jobs.any_running(), 'a task on a bank'),
        (comfyui_restart._setup_busy(), 'an installation'),
        (any(job['state'] in models.ACTIVE for job in models.jobs()['jobs']), 'a model download'),
    )
    return [phrase for active, phrase in found if active]


def not_saved():
    """What Destroy would erase for good: the full backup does not carry it."""
    counts = (
        (ImageBank.query.count(), 'image bank'),
        (VideoBank.query.count(), 'video bank'),
        (VideoDataset.query.count(), 'video dataset'),
        (VideoTestClip.query.filter(VideoTestClip.filename.isnot(None)).count(), 'video test clip'),
    )
    return [_count(number, noun) for number, noun in counts if number]


def left_out():
    """What even a computer that saves every file (lds_cloud.outgoing) cannot save from here."""
    from . import workset
    banks, models = workset.bank_folders()[1], workset.other_models()
    found = ((models, _count(models, 'model') + ' merged there or added by hand'),
             (banks, f'the files of {_count(banks, "bank")} outside {workset.HOME}'))
    return [phrase for number, phrase in found if number]


def install_problems():
    """The steps of the installation that failed at this machine's last start."""
    try:
        report = json.loads((cfg.data_dir() / INSTALL_REPORT).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []                            # not written yet: the last steps are still running
    failed = report.get('failed') if isinstance(report, dict) else None
    return [_FAILED_STEPS.get(step, f'the step "{step}" failed') for step in failed or []]


def report():
    return {'running': running(), 'not_saved': not_saved(), 'problems': install_problems()}
