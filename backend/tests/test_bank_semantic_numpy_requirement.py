"""The app's own process reads the Bank's semantic caches with numpy (#80).

bank_semantic_engine counts SigLIP 2 / CLIP readiness and feeds every curation
lane (Pick diverse, search, similar) inside the Flask interpreter. A start.bat
install puts only backend/requirements.txt there, and nothing in it pulled numpy:
the worker built the index in its own environment, the count then failed on
`import numpy`, and the Bank showed 0/N semantic-ready with Pick diverse off.

Pure text checks on the repo's files: no network, no pip.
"""
from pathlib import Path
import re

from packaging.markers import default_environment
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
import pytest

_BACKEND = Path(__file__).resolve().parents[1]


def _requirements(path):
    found = []
    for raw in path.read_text(encoding='utf-8').splitlines():
        line = raw.split('#', 1)[0].strip()
        if line and not line.startswith('-'):
            found.append(Requirement(line))
    return found


def test_the_semantic_engine_still_reads_its_caches_with_numpy():
    """The reason for the requirement below: drop both together or neither."""
    source = (_BACKEND / 'app' / 'services' / 'bank_semantic_engine.py').read_text(
        encoding='utf-8')
    assert re.search(r'^\s*import numpy as np$', source, re.M)


@pytest.mark.parametrize('python_version', ['3.11', '3.12', '3.13', '3.14'])
def test_the_core_install_gives_the_app_process_numpy(python_version):
    environment = dict(default_environment(), python_version=python_version,
                       python_full_version=f'{python_version}.0', extra='')
    numpy = [requirement for requirement in _requirements(_BACKEND / 'requirements.txt')
             if canonicalize_name(requirement.name) == 'numpy'
             and (requirement.marker is None or requirement.marker.evaluate(environment))]
    assert len(numpy) == 1, f'backend/requirements.txt gives Python {python_version} no numpy'
    # A version that publishes wheels for that Python, or the core install
    # turns into a source build: 1.26 stops at 3.12, 2.x covers the rest.
    wheel = '1.26.4' if python_version in ('3.11', '3.12') else '2.3.5'
    assert numpy[0].specifier.contains(wheel), (python_version, str(numpy[0].specifier))
