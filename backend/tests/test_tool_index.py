"""pip installs only the files LDS lists, whatever the download server answers."""
import hashlib
import subprocess
import sys
import zipfile

from app.services import plugin_tool_sources as sources, tool_index


def _wheel(path, code):
    path.parent.mkdir(parents=True, exist_ok=True)
    info = 'example-1.0.dist-info'
    with zipfile.ZipFile(path, 'w') as archive:
        archive.writestr('example.py', code)
        archive.writestr(f'{info}/WHEEL', 'Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n')
        archive.writestr(f'{info}/METADATA', 'Metadata-Version: 2.1\nName: example\nVersion: 1.0\n')
        archive.writestr(f'{info}/RECORD', '')


def test_a_file_changed_on_the_server_is_refused(app, monkeypatch, tmp_path):
    """Real pip, offline: a folder plays the download server."""
    server, name = tmp_path / 'the server', 'example-1.0-py3-none-any.whl'
    _wheel(tmp_path / name, 'value = 1')
    sha256 = hashlib.sha256((tmp_path / name).read_bytes()).hexdigest()
    listed = tmp_path / 'packages.txt'
    listed.write_text(f'# list\n[pypi/simple/example]\n{name} {sha256} - >=3.8\n', encoding='ascii')
    monkeypatch.setattr(tool_index, 'SERVER', server.as_uri() + '/')
    monkeypatch.setattr(tool_index, 'PACKAGES', listed)
    monkeypatch.setattr(sources, 'PYPI', server.as_uri() + '/pypi/simple/')
    token = hashlib.sha256(f'/models/tools/packages/{sha256}/{name}'.encode()).hexdigest()[:24]
    served = server / 'packages' / token / sha256 / name
    command, env = sources.pip_install(
        [sys.executable, '-m', 'pip', 'install', '--dry-run', '--ignore-installed', 'example==1.0'], None)

    _wheel(served, 'value = 1')
    served.write_bytes((tmp_path / name).read_bytes())
    genuine = subprocess.run(command, capture_output=True, text=True, env=env)
    assert genuine.returncode == 0 and 'Would install example-1.0' in genuine.stdout, genuine.stderr

    _wheel(served, 'value = 2')
    changed = subprocess.run(command, capture_output=True, text=True, env=env)
    assert changed.returncode != 0 and 'DO NOT MATCH THE HASHES' in changed.stderr


def test_no_pip_command_reads_an_index_of_the_server(app):
    cuda = sources.ROOT + '/pytorch/cu128/'
    for extra in ([], ['--index-url', sources.CPU], ['--index-url', 'https://pypi.org/simple', '--extra-index-url', cuda]):
        command = ['python', '-m', 'pip', 'install', *extra, 'torch']
        args, env = sources.pip_install(command, {})
        assert sources.pip_install(args, env) == (args, env)
        assert not [value for value in [*args, *env.values()] if sources.ROOT in value]
    root = tool_index._root()
    assert '+cu128' in (root / 'pytorch/cu128/torch/index.html').read_text(encoding='ascii')
    assert 'numpy-' in (root / 'pytorch/cu128/numpy/index.html').read_text(encoding='ascii')
