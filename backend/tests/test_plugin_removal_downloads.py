"""Removing a plugin can delete the model files its preparation downloaded,
never one another loaded plugin or a Setup action of the core also downloads
(the 150 GB disk of a rented LDS Cloud machine filled with leftovers)."""
import os
from types import SimpleNamespace

from app import setup_installer
from app.plugins import downloads


def _record(name, state='loaded'):
    return SimpleNamespace(manifest=SimpleNamespace(name=name), state=state)


def test_only_files_no_one_else_downloads_are_offered_and_deleted(tmp_path, monkeypatch):
    comfy = tmp_path / 'ComfyUI'
    files = {'bg': ('background_removal', 'birefnet.safetensors'),
             'sam': ('sams', 'sam3.safetensors'),
             'vae': ('vae', 'qwen_image_vae.safetensors')}
    for parts in files.values():
        path = comfy.joinpath('models', *parts)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'x' * 10)
    registry = SimpleNamespace(
        records={'remove_background': _record('Remove background'), 'camera': _record('Camera angles'),
                 'video': _record('Video lane', state='disabled')},
        model_downloads={
            'rb_birefnet': {'plugin': 'remove_background', 'dest': files['bg']},
            'rb_sam': {'plugin': 'remove_background', 'dest': files['sam']},
            'rb_vae': {'plugin': 'remove_background', 'dest': files['vae']},
            'cam_sam': {'plugin': 'camera', 'dest': files['sam']},
        })
    core = {'krea_vae': {'dest': files['vae']}}
    monkeypatch.setattr(setup_installer, '_MODEL_DOWNLOADS', core)
    monkeypatch.setattr(setup_installer, '_comfyui_root', lambda: str(comfy))
    monkeypatch.setattr(setup_installer, '_download_dest_path', lambda action: os.path.join(
        str(comfy), 'models', *(core.get(action) or registry.model_downloads[action])['dest']))

    report = downloads.removable(registry, 'remove_background')
    assert report['files'] == [{'action': 'rb_birefnet', 'path': 'models/background_removal/birefnet.safetensors',
                                'bytes': 10}]
    assert report['kept'] == [{'path': 'models/sams/sam3.safetensors', 'used_by': ['Camera angles']},
                              {'path': 'models/vae/qwen_image_vae.safetensors', 'used_by': ['Setup']}]
    assert report['unchecked'] == ['Video lane']

    result = downloads.delete(registry, 'remove_background')
    assert result == {'deleted': ['models/background_removal/birefnet.safetensors'], 'failed': [], 'bytes': 10}
    assert not comfy.joinpath('models', *files['bg']).exists()
    assert comfy.joinpath('models', *files['sam']).exists() and comfy.joinpath('models', *files['vae']).exists()
