"""pip's package index, written by LDS from the checksum list it ships.

pip accepts a download that matches the checksum its index publishes. Read from
the download server, that index would let the server vouch for its own files.
LDS writes it locally: the server supplies the files, never their checksums.
"""
import hashlib
import html
import os
from pathlib import Path
import tempfile
import threading
from urllib.parse import quote

SERVER = 'https://lds.perfectgf.fr/models/tools/'
PACKAGES = Path(__file__).with_name('tool_packages.txt')
_PYPI = 'pypi/simple'
_lock = threading.Lock()
_written = set()


def _link(row):
    name, sha256, metadata, python = row.split(' ', 3)
    if metadata == 'asset':
        folder, attributes = sha256, ''
    else:
        token = hashlib.sha256(f'/models/tools/packages/{sha256}/{name}'.encode()).hexdigest()[:24]
        folder = f'packages/{token}/{sha256}'
        attributes = '' if metadata == '-' else f' data-core-metadata="sha256={metadata}"'
    if python != '-':
        attributes += f' data-requires-python="{html.escape(python)}"'
    return f'<a href="{SERVER}{folder}/{quote(name)}#sha256={sha256}"{attributes}>{name}</a><br>\n'


def _pages(index):
    """Project name -> page. A PyTorch index also answers for PyPI's projects."""
    found = {_PYPI: {}, index: {}}
    for section in PACKAGES.read_text(encoding='ascii').split('\n[')[1:]:
        title, *rows = section.splitlines()
        owner, _, project = title.rstrip(']').rpartition('/')
        if owner in found:
            found[owner][project] = '<!DOCTYPE html>\n' + ''.join(map(_link, rows))
    if not found[index]:
        raise ValueError(f'LDS has no checksum list for the package index {index}.')
    return {**found[_PYPI], **found[index]}


def _root():
    from .. import config as cfg
    # Not resolve(): it turns a mapped drive into its network address, and pip
    # before 26 cannot read an index there.
    data = os.path.abspath(cfg.data_dir())
    if data.startswith('\\\\'):
        data = os.path.join(tempfile.gettempdir(), 'lora-dataset-studio')
    return Path(data) / 'runtimes' / 'package-index'


def _write(folder, index):
    for project, page in _pages(index).items():
        path, content = folder / project / 'index.html', page.encode('ascii')
        if not path.is_file() or path.read_bytes() != content:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)


def address(url, *, write=False):
    """The local index that replaces an index address of the LDS server.

    Any other value is returned unchanged, so a whole pip command can go through.
    `write` puts the pages in place, which pip needs and a displayed command does not.
    """
    if not url.startswith((SERVER + 'pypi/', SERVER + 'pytorch/')):
        return url
    index = url[len(SERVER):].strip('/')
    folder = _root() / index
    if write:
        with _lock:
            if folder not in _written or not folder.is_dir():
                _write(folder, index)
                _written.add(folder)
    return folder.as_uri() + '/'
