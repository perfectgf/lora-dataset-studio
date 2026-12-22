"""Install the portable Ollama server in LDS data using a publisher-pinned archive."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import subprocess
import sys
import tarfile
import tempfile
from urllib.parse import urlsplit
import zipfile

PINS = json.loads(Path(__file__).with_name('ollama_runtime_pins.json').read_text(encoding='ascii'))
TOOLS = 'https://lds.perfectgf.fr/models/tools/'
MAX_EXPANDED = 16 * 1024**3


def _platform():
    machine = platform.machine().lower()
    arch = {'x86_64': 'amd64', 'amd64': 'amd64', 'arm64': 'arm64', 'aarch64': 'arm64'}.get(machine)
    if arch is None:
        return ''
    system = platform.system().lower()
    return 'darwin' if system == 'darwin' else f'{system}-{arch}'


def local_endpoint(url):
    try:
        target = urlsplit(url or 'http://127.0.0.1:11434')
        return target.scheme in ('http', 'https') and target.hostname in ('localhost', '127.0.0.1', '::1')
    except ValueError:
        return False


def _binary_name():
    if os.name == 'nt':
        return 'ollama.exe'
    return 'ollama' if sys.platform == 'darwin' else 'bin/ollama'


def _target():
    from .. import config as cfg
    from .managed_python import assert_owned_directory
    data = cfg.data_dir().resolve()
    root = data / 'runtimes' / ('ollama-' + PINS['version'])
    assert_owned_directory(root, data)
    return data, root


def installed_binary():
    from .managed_python import assert_owned_directory
    try:
        data, root = _target()
        binary = root / _binary_name()
        marker = root / '.lds-archive-sha256'
        assert_owned_directory(marker, data)
        assert_owned_directory(binary, data)
        pin = PINS['platforms'].get(_platform())
        if pin and binary.is_file() and marker.is_file() and marker.read_text(encoding='ascii') == pin['sha256']:
            return str(binary)
    except (OSError, ValueError, UnicodeError):
        pass
    return ''


def _extract_tar(bundle, destination):
    total = 0
    for member in bundle:
        total += member.size
        if total > MAX_EXPANDED:
            raise ValueError('Ollama archive exceeds its extraction limit.')
        bundle.extract(member, destination, filter='data')


def _extract(archive, destination, filename, stage):
    if filename.endswith('.zip'):
        with zipfile.ZipFile(archive) as bundle:
            if sum(i.file_size for i in bundle.infolist()) > MAX_EXPANDED:
                raise ValueError('Ollama archive exceeds its extraction limit.')
            for item in bundle.infolist():
                name = PurePosixPath(item.filename)
                if name.is_absolute() or '..' in name.parts or ':' in item.filename or '\\' in item.filename:
                    raise ValueError('Invalid path in Ollama archive.')
            bundle.extractall(destination)
    elif filename.endswith('.tgz'):
        with tarfile.open(archive, mode='r|gz') as bundle:
            _extract_tar(bundle, destination)
    elif sys.version_info >= (3, 14):
        with tarfile.open(archive, mode='r|zst') as bundle:
            _extract_tar(bundle, destination)
    else:
        # Older supported CPython versions need a decoder for the publisher's
        # Linux tar.zst. Keep it in this operation's private staging directory.
        from . import tool_index
        from .managed_python import subprocess_env
        env = subprocess_env()
        decoder = stage / 'decoder'
        subprocess.run([sys.executable, '-I', '-m', 'pip', '--isolated', 'install',
                        '--disable-pip-version-check', '--no-input', '--no-deps',
                        '--only-binary=:all:', '--index-url',
                        tool_index.address(TOOLS + 'pypi/simple/', write=True),
                        '--target', str(decoder), 'zstandard==0.25.0'], env=env, check=True,
                       capture_output=True)
        subprocess.run([sys.executable, '-I', str(Path(__file__).resolve()), str(decoder),
                        str(archive), str(destination)], env=env, check=True, capture_output=True)


def install(log, progress):
    import requests
    from filelock import FileLock
    from .. import capabilities, config as cfg
    from ..timeout_settings import network_timeout
    pin = PINS['platforms'].get(_platform())
    if capabilities.probe_ollama().get('ok'):
        log('Using the configured Ollama server.')
        return 0
    if not pin or not local_endpoint(cfg.get('ollama.url')):
        raise ValueError('The configured Ollama server is unavailable. Check its address in Local tools.')
    if capabilities._ollama_binary():
        log('Using the installed Ollama runtime.')
        return 0
    data, root = _target()
    root.parent.mkdir(exist_ok=True, parents=True)
    from .managed_python import assert_owned_directory
    lock = root.with_name(root.name + '.install-lock')
    assert_owned_directory(lock, data)
    with FileLock(str(lock), timeout=1800):
        if installed_binary():
            return 0
        if root.exists():
            raise ValueError('The private Ollama runtime folder already exists without a valid receipt.')
        url = TOOLS + pin['sha256'] + '/' + pin['file']
        log('Downloading the Ollama ' + PINS['version'] + ' runtime from LDS.')
        with tempfile.TemporaryDirectory(prefix='.ollama-', dir=root.parent) as temporary:
            stage = Path(temporary)
            archive = stage / 'download'
            digest = hashlib.sha256()
            received = 0
            with requests.get(url, stream=True, allow_redirects=False, timeout=network_timeout((15, 90)),
                              headers={'Accept-Encoding': 'identity'}) as response, archive.open('xb') as stream:
                if response.status_code != 200:
                    raise ValueError(f'The LDS runtime server returned HTTP {response.status_code}.')
                for chunk in response.iter_content(1024 * 1024):
                    received += len(chunk)
                    if received > pin['bytes']:
                        raise ValueError('Unexpected Ollama runtime size.')
                    digest.update(chunk)
                    stream.write(chunk)
                    progress(received, pin['bytes'])
            if received != pin['bytes'] or digest.hexdigest() != pin['sha256']:
                raise ValueError('Ollama archive failed its size or SHA-256 check.')
            log('Extracting the verified Ollama runtime.')
            extracted = stage / 'runtime'
            extracted.mkdir()
            _extract(archive, extracted, pin['file'], stage)
            binary = extracted / _binary_name()
            if not binary.is_file():
                raise ValueError('The Ollama archive is missing its executable.')
            (extracted / '.lds-archive-sha256').write_text(pin['sha256'], encoding='ascii')
            extracted.rename(root)
    log('Ollama is installed. Start it from Local tools when ready.')
    return 0


if __name__ == '__main__':
    sys.path.insert(0, sys.argv[1])
    import zstandard
    with open(sys.argv[2], 'rb') as packed, zstandard.ZstdDecompressor().stream_reader(packed) as stream:
        with tarfile.open(fileobj=stream, mode='r|') as bundle:
            _extract_tar(bundle, sys.argv[3])
