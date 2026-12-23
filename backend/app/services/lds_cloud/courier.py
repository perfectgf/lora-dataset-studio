"""Carries the person's work between a rented machine and the vault of their computer.

``save`` brings here what changed on the machine since the last save (its side: ``outgoing``).
``Return`` puts a save back on a new machine (its side: ``incoming``): first what the person needs to
work, then, once LDS restarted on their base, everything else while they already work.
Both take up where they were cut, and neither keeps a file it could not check.
"""
import hashlib
import json
import logging
import os
import time
import urllib.parse
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from . import channel, frames, vault, workset

log = logging.getLogger(__name__)

API = '/api/cloud-machine/work/'
POLL = 2
PREPARING = 30 * 60           # the machine copies its databases and lists its files
TRIES = 8                     # in a row, without one more byte in between
PAUSE = 10
LISTING_MAX = 512 * 1024 * 1024
GREW_MAX = 4 * 10 ** 9        # files grow while they are read (a log, a save being written), not without end
BATCH = channel.PIECE         # one request
_ORDER = {'loras': 0, 'output': 1, 'data': 2}


class Failed(Exception):
    """A message for the person."""


def _said(data, fallback):
    return str((data or {}).get('error') or fallback) if isinstance(data, dict) else fallback


def _heard_from(status):
    """While LDS restarts there, the machine's proxy answers for it: nobody refused anything."""
    if status in (502, 503, 504):
        raise channel.ChannelError('The machine is not answering.')


def _ask(link, path, body=None, fallback='The machine did not accept this request.', timeout=None):
    status, data = link.get_json(API + path, timeout=timeout) if body is None else link.post_json(API + path, body, timeout=timeout)
    _heard_from(status)
    if status != 200 or not isinstance(data, dict) or not data.get('ok'):
        raise Failed(_said(data, fallback))
    return data


# ── from the machine to this computer ───────────────────────────────────────

def _prepared(link, known):
    """The machine reads its work. Returns the id of its save, or None when nothing changed."""
    save_id = str(_ask(link, 'start', {'known': known}).get('id'))
    deadline, missed = time.time() + PREPARING, 0
    while time.time() < deadline:
        try:
            state = _ask(link, 'status?id=' + urllib.parse.quote(save_id))
            missed = 0
        except channel.ChannelError:
            missed += 1
            if missed > TRIES:
                raise
            state = {}
        if state.get('state') == 'ready':
            return save_id
        if state.get('state') == 'unchanged':
            return None
        if state.get('state') == 'error':
            raise Failed(state.get('error') or 'The machine could not read its work.')
        time.sleep(POLL)
    raise Failed('The machine did not list its work in time.')


def _listing(link, save_id):
    raw = bytearray()
    with link.reading(API + 'listing?id=' + urllib.parse.quote(save_id)) as (read, _size):
        while True:
            part = read(channel.CHUNK)
            if not part:
                break
            raw += part
            if len(raw) > LISTING_MAX:
                raise Failed('The machine sent an unreadable list of files.')
    try:
        listing = json.loads(bytes(raw))['work']
        files = listing['files']
        names = {(item['root'], item['path']) for item in files}
        good = (len(names) == len(files) and ('data', workset.BASE) in names
                and all(workset.valid(item['root'], item['path']) and isinstance(item.get('seen', []), list)
                        and all(type(item[name]) is int and item[name] >= 0 for name in ('size', 'mtime_ns'))
                        for item in files))
    except (ValueError, KeyError, TypeError):
        good = False
    if not good:
        raise Failed('The machine sent an unreadable list of files.')
    return listing


class _Fetch:
    """Receives the files the machine was asked for, in order, into the vault."""

    def __init__(self, save_id, files, progress):
        self.save_id, self.files, self.progress = save_id, files, progress
        self.done, self.total, self.grew = 0, 0, 0
        self.gone = set()

    def run(self, link, wanted, reconnect):
        """Returns the numbers of the files that changed while they were read."""
        self.changed, self.wanted, self.at = [], wanted, 0
        self.held, self.digest, self.out = 0, hashlib.sha256(), None
        missed, before = 0, None
        try:
            while self.at < len(wanted):
                try:
                    self._read(link)
                except (channel.ChannelError, frames.Cut):
                    missed = missed + 1 if before == (self.at, self.held) else 1
                    before = (self.at, self.held)
                    if missed > TRIES:
                        raise channel.ChannelError('The machine stopped answering while LDS saved your work.') from None
                    time.sleep(PAUSE if missed > 1 else POLL)
                    link = reconnect() or link
        finally:
            if self.out is not None:
                self.out.close()
        return self.changed

    def _read(self, link):
        query = urllib.parse.urlencode({'id': self.save_id, 'at': self.at, 'offset': self.held})
        with link.reading(API + 'stream?' + query) as (read, _size):
            for file in frames.Stream(read):
                if self.at >= len(self.wanted) or file.header.get('n') != self.wanted[self.at] \
                        or file.header.get('offset') != self.held:
                    raise Failed('The machine sent a file LDS did not ask for.')
                self._one(self.wanted[self.at], file)
        if self.at < len(self.wanted):
            raise frames.Cut('Files are missing.')

    def _one(self, number, file):
        path = vault.receiving(number)
        if self.out is None:
            self.out = open(path, 'wb')
        size = self.files[number]['size']
        for block in file:
            self.out.write(block)
            self.digest.update(block)
            self.held += len(block)
            self.done += len(block)
            if self.held > size:
                self.grew += min(len(block), self.held - size)
                if self.grew > GREW_MAX:
                    raise Failed('The machine sent more than it announced.')
            self.progress(min(self.done, self.total), self.total)
        self.out.flush()
        os.fsync(self.out.fileno())       # Destroy can erase the only other copy right after
        self.out.close()
        outcome = file.trailer
        if outcome.get('unreadable'):
            raise Failed(f'The machine cannot read one of its files: {self.files[number]["path"]}.')
        if outcome.get('gone'):
            path.unlink()
            self.gone.add(number)
        else:
            sha256 = self.digest.hexdigest()
            vault.keep(path, sha256)
            self.files[number].update(sha256=sha256, size=self.held)
            if outcome.get('changed'):
                self.changed.append(number)
        self.at, self.held, self.digest, self.out = self.at + 1, 0, hashlib.sha256(), None


def save(link, *, machine, label, started_from, progress, reconnect, aside=False):
    """Save the machine's work here. ``started_from``: what this computer put on it, a save's id or
    ``zip:<name>``. ``aside``: the work saved here could not reach it, so its own is kept beside.
    Returns the summary of the save, or None when nothing changed since the last one."""
    mine = next((item for item in vault.saves() if item.get('machine') == machine and item.get('label') == label
                 and bool(item.get('aside')) == aside), None)
    known = mine['state'] if mine and vault.whole(mine) else None
    save_id = _prepared(link, known)
    if save_id is None:
        return None
    listing = _listing(link, save_id)
    files, previous = listing['files'], mine['id'] if mine else started_from
    held = {(item['root'], item['path']): item for item in (vault.files(previous) if vault.get(previous) else ())}
    wanted = []
    for number, item in enumerate(files):
        before = held.get((item['root'], item['path']))
        # A file this computer is still sending back is not on the machine yet: only here.
        same = before and (item.get('pending') or before.get('seen') == item.get('seen')) and vault.holds(before)
        if same:
            # It keeps its date when it lands there: the next save then knows it without reading it.
            item.update(sha256=before['sha256'], size=before['size'], seen=before.get('seen'))
        elif item.pop('pending', False):
            raise Failed(f'This computer no longer has one of your saved files: {item["path"]}.')
        else:
            wanted.append(number)
    fetch = _Fetch(save_id, files, progress)
    fetch.total = sum(files[number]['size'] for number in wanted)
    vault.room_for(fetch.total)
    progress(0, fetch.total)
    todo = wanted
    try:
        for _attempt in range(2):     # a file that changed while it was read is read once more
            if not todo:
                break
            _ask(link, 'want', {'id': save_id, 'files': todo})
            todo = fetch.run(link, todo, reconnect)
    finally:
        vault.forget_received()
    names = ('root', 'path', 'size', 'mtime_ns', 'seen', 'sha256')
    kept = [{name: item[name] for name in names if name in item}
            for number, item in enumerate(files) if number not in fetch.gone]
    try:
        summary = vault.add(kept, machine=machine, label=label, state=listing.get('state'), previous=previous,
                            config=listing.get('config') if isinstance(listing.get('config'), dict) else {}, aside=aside)
    except (ValueError, StopIteration):
        raise Failed('The machine sent an unreadable base. Try again.') from None
    try:
        _ask(link, 'finish', {'id': save_id})
    except (Failed, channel.ChannelError):          # its copies go at its next save
        log.info('LDS Cloud: the machine did not confirm the end of the save')
    return summary


# ── from this computer to a new machine ─────────────────────────────────────

class Return:
    """A save on its way back to a new machine."""

    def __init__(self, summary, progress):
        self.id, self.progress = summary['id'], progress
        # The base first: incoming expects it there. Then the small files the person needs to work,
        # and the others in the order that serves them best.
        files = vault.files(self.id)
        if len(files) != summary.get('files'):
            raise Failed('Your saved work can no longer be read on this computer.')
        listed = sorted(files, key=lambda item: (
            (item['root'], item['path']) != ('data', workset.BASE),
            not workset.first(item['root'], item['path'], item['size']),
            _ORDER.get(item['root'], 3), item['size'] > workset.FIRST_FILE, item['path']))
        self.files = listed
        self.first = sum(1 for item in listed if workset.first(item['root'], item['path'], item['size']))
        self.first_bytes = sum(item['size'] for item in listed[:self.first])
        self.bytes = sum(item['size'] for item in listed)
        self.left, self.parts, self.lost, self.state = set(), {}, set(), None

    # what the machine still needs

    def _heard(self, report):
        report = report if isinstance(report, dict) else {}
        self.state = report.get('state')
        if self.state == 'failed':
            raise Failed(report.get('error') or 'The machine could not put your saved work in place.')
        if self.state in ('receiving', 'placed'):
            self.left = {n for start, end in report.get('missing') or [] for n in range(start, end + 1)
                         if n < len(self.files)} - self.lost
            self.parts = {int(n): size for n, size in (report.get('parts') or {}).items() if str(n).isdigit()}

    def begin(self, link):
        """Tell the machine what comes, or learn what it already has."""
        names = ('root', 'path', 'size', 'mtime_ns', 'sha256')
        raw = json.dumps({'id': self.id, 'first': self.first,
                          'files': [{name: item[name] for name in names} for item in self.files]},
                         separators=(',', ':')).encode('ascii')
        blocks = (raw[at:at + frames.BLOCK] for at in range(0, len(raw), frames.BLOCK))
        status, data = link.send(API + 'begin', [*frames.pack({'z': True}, blocks, dict), frames.END])
        _heard_from(status)
        if status == 404:
            raise Failed('The LDS on this machine is older and cannot take your saved work. Update it there '
                         '(Settings → Updates), then try again.')
        if status != 200 or not isinstance(data, dict) or not data.get('ok'):
            raise Failed(_said(data, 'The machine did not accept your saved work.'))
        self._heard(data.get('work'))

    def _report(self, link):
        self._heard(_ask(link, 'return').get('work'))

    # sending

    def _batch(self, numbers):
        """One request: its ``parts``, the raw bytes it carries, the files it completes, and the piece it
        carries of a larger one, as (number, the bytes of it sent by then)."""
        parts, carried, complete, piece = [], 0, [], None
        for number in numbers:
            if carried >= BATCH:
                break
            item, offset = self.files[number], self.parts.get(number, 0)
            try:
                with open(vault.object_path(item['sha256']), 'rb') as source:
                    if os.fstat(source.fileno()).st_size != item['size']:
                        raise OSError('cut short')
                    source.seek(offset)
                    blocks = []
                    while carried < BATCH:
                        block = source.read(min(frames.BLOCK, BATCH - carried))
                        if not block:
                            break
                        blocks.append(block)
                        carried += len(block)
            except OSError:
                log.warning('LDS Cloud: a saved file can no longer be read on this computer')
                self.lost.add(number)
                continue
            sent = offset + sum(map(len, blocks))
            parts += frames.pack({'n': number, 'offset': offset, 'z': frames.compressible(item['path'])}, blocks, dict)
            if sent >= item['size']:
                complete.append(number)
            else:
                piece = (number, sent)
        return {'parts': [*parts, frames.END], 'carried': carried, 'complete': complete, 'piece': piece, 'sent': 0}

    def _done_bytes(self, until):
        return sum(item['size'] for n, item in enumerate(self.files[:until]) if n not in self.left) \
            + sum(size for n, size in self.parts.items() if n in self.left and n < until)

    def _missing(self, until, running=()):
        """The files below ``until`` that no request carries yet."""
        carried = {n for request in running for n in (*request['complete'], *(request['piece'] or ())[:1])}
        return sorted(n for n in self.left - self.lost - carried if n < until)

    def _post(self, link, request):
        wire = sum(map(len, request['parts']))

        def progress(sent):
            request['sent'] = request['carried'] * sent // wire
        return link.send(API + 'put', request['parts'], progress=progress)

    def _together(self, pool, link, until, total):
        """Send, several requests at once, until nothing is left or one of them goes wrong: the others then
        end first. Returns (how many the machine took, {the files it refused: why}, what went wrong)."""
        running, taken, refused, wrong = {}, 0, {}, None
        while True:
            while not wrong and not refused and len(running) < channel.SENDERS:
                numbers = self._missing(until, running.values())
                if not numbers:
                    break
                request = self._batch(numbers)
                if request['complete'] or request['piece']:
                    running[pool.submit(self._post, link, request)] = request
            if not running:
                return taken, refused, wrong
            for future in wait(running, timeout=1, return_when=FIRST_COMPLETED).done:
                request = running.pop(future)
                try:
                    status, data = future.result()
                    _heard_from(status)
                except channel.ChannelError as exc:
                    wrong = wrong or exc
                    continue
                if status != 200 or not isinstance(data, dict) or not data.get('ok'):
                    wrong = Failed(_said(data, 'The machine did not take your saved files.'))
                    continue
                taken += 1
                refused.update({item.get('n'): item.get('why') for item in data.get('refused') or [] if isinstance(item, dict)})
                for number in request['complete']:
                    self.parts.pop(number, None)
                    if number not in refused:
                        self.left.discard(number)
                if request['piece']:
                    self.parts.update([request['piece']])
            self.progress(self._done_bytes(until) + sum(request['sent'] for request in running.values()), total)

    def _send(self, link, until, reconnect):
        """Send the files below ``until`` that the machine misses."""
        total = sum(item['size'] for item in self.files[:until])
        missed, damaged = 0, {}
        with ThreadPoolExecutor(channel.SENDERS, thread_name_prefix='lds-cloud-send') as pool:
            while self._missing(until):
                self.left -= self.lost
                self.progress(self._done_bytes(until), total)
                taken, refused, wrong = self._together(pool, link, until, total)
                missed = (0 if taken else missed) + 1 if wrong else 0
                if wrong and (missed > TRIES or not isinstance(wrong, channel.ChannelError)):
                    raise wrong
                if wrong:
                    time.sleep(PAUSE if missed > 1 else POLL)
                    link = reconnect() or link
                for number, why in refused.items():
                    damaged[number] = damaged.get(number, 0) + (why == 'damaged')
                    if damaged[number] > 1:       # twice: it is this computer's copy that is
                        log.warning('LDS Cloud: a saved file is damaged on this computer')
                        self.lost.add(number)
                if refused or wrong:
                    self._again(link)
        self.progress(total, total)

    def _again(self, link):
        try:
            self._report(link)
        except channel.ChannelError:              # the next request says so too, and is counted
            pass

    def send_first(self, link, reconnect):
        self._send(link, self.first, reconnect)
        if 0 in self.lost:
            raise Failed('The saved base can no longer be read on this computer.')

    def send_rest(self, link, reconnect):
        self._send(link, len(self.files), reconnect)
        if self.lost:
            self.commit(link)                     # the machine stops waiting for them

    def commit(self, link):
        """Ask the machine to restart on the person's base. Returns 'busy' while something runs there,
        'restarting', or 'placed' when it already did."""
        status, data = link.post_json(API + 'commit', {'lost': sorted(self.lost)})
        _heard_from(status)
        if status == 409 and isinstance(data, dict) and data.get('code') == 'busy':
            return 'busy'
        if status != 200 or not isinstance(data, dict) or not data.get('ok'):
            raise Failed(_said(data, 'The machine could not put your saved work in place.'))
        return data.get('state')

    def placed(self, link):
        """After the restart: the machine runs on the person's base, or says why not."""
        self._report(link)
        if self.state != 'placed':
            raise Failed('The machine could not put your saved work in place.')
