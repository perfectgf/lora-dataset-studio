"""start.sh, the Linux and macOS counterpart of start.bat (issue #78).

Nobody double-clicks it on the machines that run this suite, so what is checked
here is what would break it for everyone at once without a single line of its
logic changing: the line endings, the executable bit, and the hand-over to the
supervisor that makes "Update & restart" work.
"""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
START_SH = ROOT / 'start.sh'


def _code_lines():
    for line in START_SH.read_text(encoding='utf-8').splitlines():
        code = line.strip()
        if code and not code.startswith('#'):
            yield code


def test_it_reaches_a_windows_checkout_with_unix_line_endings():
    """With CRLF the first line asks for the interpreter '/bin/sh\\r': "bad
    interpreter" on Linux and macOS. .gitattributes pins LF for this file, so the
    working tree is checked rather than the blob."""
    raw = START_SH.read_bytes()
    assert raw.startswith(b'#!/bin/sh\n')
    assert b'\r' not in raw


def test_git_keeps_it_executable():
    """./start.sh is the documented command; without the bit it answers
    "Permission denied". Windows checkouts cannot show the bit, the index can."""
    git = shutil.which('git')
    if not git or not (ROOT / '.git').exists():
        pytest.skip('not a git checkout')
    listed = subprocess.run([git, 'ls-files', '-s', '--', 'start.sh'], cwd=ROOT,
                            capture_output=True, text=True)
    if listed.returncode != 0 or not listed.stdout.strip():
        pytest.skip('start.sh is not tracked here')
    assert listed.stdout.split()[0] == '100755'


def test_it_hands_over_to_the_supervisor_with_exec():
    """The supervisor is what relaunches the app after "Update & restart" and a
    plugin change. exec leaves no shell behind: nothing goes on reading a start.sh
    that the update just rewrote, and Ctrl+C reaches Python directly."""
    lines = list(_code_lines())
    assert lines[-1] == 'exec "$VPY" backend/supervise.py'
    opt_out = lines.index('exec "$VPY" backend/run.py')
    assert 'LDS_SUPERVISE' in lines[opt_out - 1]
