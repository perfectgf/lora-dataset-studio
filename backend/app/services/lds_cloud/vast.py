"""vast.ai for LDS Cloud: the account, the offers, and the one machine this installation rents.

Every call uses the person's own key (the VAST_API_KEY secret, shared with cloud training). A machine
is only ever named by the id this installation stored when it rented it: nothing here stops or
destroys a machine it did not create, and the account's other machines are read only to recover a
rental whose answer was lost, by its own unique label.

The LDS installer travels inside the rental request (gzip + base64 in the on-start script), so no
server of the project is involved and nothing has to be published for a machine to install LDS.
"""
import base64
import gzip
import http.client
import json
import os
import re
import secrets
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = 'https://console.vast.ai/api/v0'
# The instance LIST lives in v1 only: vast.ai answers 410 deprecated_endpoint to the v0 list
# (seen on 2026-12-13). The single-instance calls stay on v0, like services.vast_client.
API_V1 = 'https://console.vast.ai/api/v1'
# vast.ai's ComfyUI image, at the ComfyUI release a current local install runs (0.48.0),
# so a rented machine has the same built-in nodes.
IMAGE = 'vastai/comfy:v0.48.0-cuda-12.9-py312'
# Never 'lds-': LDS installations clean up the 'lds-*' training machines they do not know.
LABEL_PREFIX = 'ldscloud-'
DISK_GB = 150             # the smallest disk; a cloud profile can ask for more (profile.totals)
MAX_DISK_GB = 400
MAX_PER_HOUR = 0.80
# A price that moved by up to this much since the list still rents: the confirmation shows the cap.
PRICE_SLACK = 0.05
GPU_RANK = {'RTX 4090': 0, 'RTX 5090': 1}
PLAN_HOURS = 2.0          # the estimate shown next to each offer
PLAN_GB = 60              # what a first session downloads: LDS, Krea 2, a training base
PLAN_UP_GB = 3            # and what it sends back: the work saved on the person's computer
PORTS = {'portal': 1111, 'comfy': 8188, 'lds': 5050}
COMFY_INTERNAL, LDS_INTERNAL = 18188, 15050
ONSTART_LIMIT = 15000     # vast.ai's on-start field
CONFIRM_WAITS = (0, 2, 4, 8)   # seconds before each look at a machine just destroyed: it may stay listed a moment
# A test of an unreleased branch: this computer's LDS_CLOUD_BRANCH (and LDS_CLOUD_REPO) reach the
# installer as LDS_BRANCH and LDS_REPO. Never shown in the app; the default stays v2 of the public repo.
_BRANCH = re.compile(r'[A-Za-z0-9][A-Za-z0-9._/-]{0,199}')
_REPO = re.compile(r'https://github[.]com/[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}')
PROVISION = Path(__file__).with_name('provision.sh')
SEARCH = {'gpu_ram': {'gte': 23552}, 'reliability': {'gte': 0.98}, 'rentable': {'eq': True},
          'dph_total': {'lte': MAX_PER_HOUR}, 'num_gpus': {'eq': 1}, 'type': 'ondemand', 'limit': 200,
          'verified': {'eq': True}, 'inet_down': {'gte': 1500}, 'disk_space': {'gte': DISK_GB},
          'cuda_max_good': {'gte': 12.9}}


class VastError(Exception):
    """A message for the person, and the HTTP status the route answers with."""

    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status


class OfferGone(VastError):
    """Someone else rented this offer first: another one can still do."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):   # the key never follows a redirect
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def call(key, method, path, body=None, timeout=30, base=API):
    """One vast.ai REST call. Returns (status, json or {'_error': text}); the key never appears in it."""
    data = json.dumps(body).encode() if body is not None else None
    headers = {'Authorization': 'Bearer ' + key, 'Accept': 'application/json'}
    if data is not None:
        headers['Content-Type'] = 'application/json'
    request = urllib.request.Request(base + path, data=data, method=method, headers=headers)
    try:
        with _OPENER.open(request, timeout=timeout) as response:
            raw = response.read()
            return response.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as exc:
        text = exc.read().decode('utf-8', 'replace').replace(key, '[key]')
        return exc.code, {'_error': ' '.join(text.split())[:300]}
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return 0, {'_error': str(exc).replace(key, '[key]')[:200]}


def _refused(code):
    return code in (401, 403)


# ── the account ─────────────────────────────────────────────────────────────

def account(key):
    """{'connected': True, 'credit': dollars} or {'connected': False, 'reason': ...}, with
    ``refused`` when only a new key can help."""
    code, data = call(key, 'GET', '/users/current/')
    if _refused(code):
        return {'connected': False, 'refused': True,
                'reason': 'vast.ai refused this key. Create a new key and paste it again.'}
    if code != 200 or not isinstance(data, dict):
        return {'connected': False, 'reason': 'vast.ai did not answer. Try again in a moment.'}
    credit = data.get('credit')
    return {'connected': True,
            'credit': round(float(credit), 2) if isinstance(credit, (int, float)) and not isinstance(credit, bool)
            else None}


# ── the offers ──────────────────────────────────────────────────────────────

def disk_per_hour(row, disk_gb):
    """The machine's disk, billed while it runs and while it is stopped: each host sets its price, per GB
    per 30-day month. 0 when ``row``, an offer or an instance, does not give it."""
    price = row.get('storage_cost')
    known = isinstance(price, (int, float)) and isinstance(disk_gb, (int, float))
    return float(price) * disk_gb / 720 if known else 0.0


def per_hour(offer, disk_gb=DISK_GB):
    """GPU and the machine's disk, per hour."""
    return float(offer.get('dph_total') or 0) + disk_per_hour(offer, disk_gb)


def search_body(disk_gb=DISK_GB):
    """vast.ai's search, for hosts that can give the machine this disk."""
    return {**SEARCH, 'disk_space': {'gte': disk_gb}}


def runs_the_trainer(offer):
    """AI Toolkit's PyTorch for an RTX 50 card needs a driver that supports CUDA 13.0
    (aitoolkit_install.cuda_build): on an older one the person could rent, but never train. An offer
    that does not say its version passes: vast.ai's search already filtered it."""
    if offer.get('gpu_name') != 'RTX 5090':
        return True
    try:
        return float(offer.get('cuda_max_good') or 13.0) >= 13.0
    except (TypeError, ValueError):
        return True


def rank(offers, hours=PLAN_HOURS, gigabytes=PLAN_GB, disk_gb=DISK_GB):
    """The offers worth showing, cheapest first for a first session (GPU time, disk and downloads).
    ``machine_id`` names the host machine: vast.ai gives it a new offer id at each search."""
    kept = []
    for offer in offers or []:
        price = offer.get('dph_total')
        if offer.get('gpu_name') not in GPU_RANK or not isinstance(price, (int, float)) or price > MAX_PER_HOUR:
            continue
        if float(offer.get('reliability2') or offer.get('reliability') or 0) < 0.995:
            continue
        if (offer.get('cpu_ram') or 10 ** 9) < 30000:
            continue
        if not runs_the_trainer(offer):
            continue
        traffic, back = float(offer.get('inet_down_cost') or 0), float(offer.get('inet_up_cost') or 0)
        hourly, ends = per_hour(offer, disk_gb), offer.get('end_date')
        kept.append({'id': offer.get('id'), 'machine_id': offer.get('machine_id'), 'gpu': offer['gpu_name'],
                     'per_hour': round(hourly, 3), 'disk_gb': disk_gb,
                     'traffic_per_gb': round(traffic, 4), 'download_mbps': round(offer.get('inet_down') or 0),
                     'reliability': round(float(offer.get('reliability2') or offer.get('reliability') or 0), 4),
                     'where': str(offer.get('geolocation') or ''),
                     'ends_at': float(ends) if isinstance(ends, (int, float)) and ends > 0 else None,
                     'estimate': round(hourly * hours + traffic * gigabytes + back * PLAN_UP_GB, 2)})
    kept.sort(key=lambda o: (o['estimate'], GPU_RANK[o['gpu']]))
    return kept


def offers(key, limit=3, gigabytes=PLAN_GB, disk_gb=DISK_GB):
    """The best offers; ``gigabytes`` is what the machine downloads first and ``disk_gb`` its disk
    (both from the cloud profile)."""
    code, data = call(key, 'POST', '/bundles/', search_body(disk_gb))
    if _refused(code):
        raise VastError('vast.ai refused this key. Create a new key and paste it again.', 401)
    if code != 200:
        raise VastError('vast.ai did not list its machines. Try again in a moment.')
    return rank((data or {}).get('offers'), gigabytes=gigabytes, disk_gb=disk_gb)[:limit]


def price_cap(per_hour_seen):
    """The most LDS rents the machine for, after the person saw ``per_hour_seen`` in the list."""
    return round(float(per_hour_seen) * (1 + PRICE_SLACK), 3)


def find_offer(key, chosen, disk_gb=DISK_GB):
    """The machine the person chose, as vast.ai offers it now: the same offer when still listed,
    else another offer of the same host machine and GPU (a multi-GPU host gets a new offer id at
    each search, one per free slot). None when that machine is no longer offered; 409 when it now
    costs more than the cap the confirmation showed."""
    listed = offers(key, limit=200, disk_gb=disk_gb)
    same = [o for o in listed if str(o['id']) == str(chosen.get('id'))]
    if not same and chosen.get('machine_id') is not None:
        same = [o for o in listed if str(o.get('machine_id')) == str(chosen['machine_id'])
                and o['gpu'] == chosen.get('gpu')]
    if not same:
        return None
    offer = min(same, key=lambda o: o['per_hour'])
    cap = price_cap(chosen['per_hour'])
    if offer['per_hour'] > cap:
        raise VastError(f'This machine now costs ${offer["per_hour"]:.2f} per hour, more than the ${cap:.2f} '
                        'you accepted. Look again and choose.', 409)
    return offer


def next_offer(key, chosen, refused, gigabytes=PLAN_GB, disk_gb=DISK_GB):
    """The next machine like the one the person chose, or None: the same GPU, at no more per hour than
    the cap the confirmation showed, and no dearer for a first session (a cheap hour can hide costly
    downloads). ``refused`` are the offers vast.ai just refused: their hosts are left out, since a
    host with several GPUs goes on listing the one it gave away."""
    ids, hosts = {str(o['id']) for o in refused}, {str(o['machine_id']) for o in refused if o.get('machine_id')}
    cap, session = price_cap(chosen['per_hour']), float(chosen.get('estimate') or 0) * (1 + PRICE_SLACK)
    for offer in offers(key, limit=200, gigabytes=gigabytes, disk_gb=disk_gb):       # cheapest first
        if (offer['gpu'] == chosen.get('gpu') and offer['per_hour'] <= cap and offer['estimate'] <= session
                and str(offer['id']) not in ids and str(offer.get('machine_id')) not in hosts):
            return offer
    return None


# ── the rental ──────────────────────────────────────────────────────────────

def build_env():
    """The image's portal publishes LDS, ComfyUI and itself behind its own access token."""
    args = f'--disable-auto-launch --port {COMFY_INTERNAL} --enable-cors-header --max-upload-size 4096'
    portal = '|'.join([f'localhost:{PORTS["portal"]}:11111:/:Instance Portal',
                       f'localhost:{PORTS["comfy"]}:{COMFY_INTERNAL}:/:ComfyUI',
                       f'localhost:{PORTS["lds"]}:{LDS_INTERNAL}:/:LoRA Dataset Studio'])
    env = {f'-p {port}:{port}': '1' for port in PORTS.values()}
    env.update({'OPEN_BUTTON_PORT': str(PORTS['lds']), 'OPEN_BUTTON_TOKEN': '1', 'DATA_DIRECTORY': '/workspace/',
                'ENABLE_HTTPS': 'true', 'COMFYUI_ARGS': args, 'PORTAL_CONFIG': portal})
    return env


def cloud_source(environ=None):
    """{'LDS_BRANCH'[, 'LDS_REPO']} for the installer from LDS_CLOUD_BRANCH and LDS_CLOUD_REPO, or {}
    (v2 of the public repo). A repository alone changes nothing. A value that is not a branch name,
    or not an https GitHub repository, refuses the rental instead of installing something else."""
    env = os.environ if environ is None else environ
    branch, repo = (env.get('LDS_CLOUD_BRANCH') or '').strip(), (env.get('LDS_CLOUD_REPO') or '').strip()
    if not branch:
        return {}
    if not _BRANCH.fullmatch(branch) or '..' in branch or '//' in branch or branch.endswith(('/', '.', '.lock')):
        raise VastError('LDS_CLOUD_BRANCH on this computer is not a branch name. Fix or remove it, then rent '
                        'again.', 400)
    source = {'LDS_BRANCH': branch}
    if repo:
        if not _REPO.fullmatch(repo) or '..' in repo:
            raise VastError('LDS_CLOUD_REPO on this computer is not an https GitHub repository. Fix or remove '
                            'it, then rent again.', 400)
        source['LDS_REPO'] = repo
    return source


def build_onstart(script=None, source=None):
    """Write the installer, run it in the background, then hand over to the image as usual.
    ``source`` (cloud_source) sets the branch and repository the installer clones."""
    raw = PROVISION.read_bytes() if script is None else script
    raw = raw.replace(b'\r\n', b'\n')   # bash on the machine: a Windows checkout's CR would break every line
    packed = base64.b64encode(gzip.compress(raw, 9)).decode('ascii')
    text = '\n'.join([
        '#!/bin/bash',
        '# LDS Cloud: install LDS in the background, then start the image as usual.',
        f'echo "{packed}" | base64 -d | gunzip > /root/lds-provision.sh',
        'mkdir -p /var/log/portal',
        # Validated values: no quote, space or shell character can reach this line.
        '(' + ''.join(f"{name}='{value}' " for name, value in sorted((source or {}).items()))
        + 'bash /root/lds-provision.sh > /var/log/portal/lds-provision.log 2>&1 &)',
        'exec /opt/instance-tools/bin/entrypoint.sh',
        '',
    ])
    if len(text) > ONSTART_LIMIT:
        raise VastError('The LDS installer is too long for a vast.ai machine.', 500)
    return text


def rental_body(label, disk_gb=DISK_GB):
    return {'image': IMAGE, 'label': label, 'disk': disk_gb, 'runtype': 'jupyter',
            'env': build_env(), 'onstart': build_onstart(source=cloud_source())}


def new_label():
    return LABEL_PREFIX + secrets.token_hex(3)


def _reason(data):
    """vast.ai's own words about a refusal, without its codes: '' when it gave none."""
    text = str((data or {}).get('_error') or '') if isinstance(data, dict) else ''
    said = re.search(r'"msg"\s*:\s*"((?:[^"\\]|\\.)*)', text)
    said = said.group(1) if said else ('' if text.startswith('{') else text)
    return re.sub(r'^error \d+(/\d+)?:\s*', '', said).replace('\\"', '"').strip()[:160]


def rent(key, offer_id, label, disk_gb=DISK_GB):
    """Rent the offer. Returns the new machine id; raises OfferGone when someone else has it, VastError
    for another refusal, and with status 504 when the answer was lost (the caller then looks the
    label up before saying anything)."""
    code, data = call(key, 'PUT', f'/asks/{int(offer_id)}/', rental_body(label, disk_gb), timeout=60)
    contract = str((data or {}).get('new_contract') or '') if isinstance(data, dict) else ''
    if code == 200 and isinstance(data, dict) and data.get('success') is True and contract.isdigit():
        return contract
    if _refused(code):
        raise VastError('vast.ai refused this key. Create a new key and paste it again.', 401)
    if 400 <= code < 500 and code != 408:
        message = str((data or {}).get('_error') or '') if isinstance(data, dict) else ''
        if 'credit' in message.lower() or 'balance' in message.lower():
            raise VastError('Your vast.ai credit is too low for this machine. Add credit, then try again.', 402)
        # Seen on 2026-12-22: 400 invalid_args or 410, both with no_such_ask in the text.
        if code in (404, 410) or 'no_such_ask' in message:
            raise OfferGone('This machine was just taken. Choose another one.', 409)
        reason = _reason(data).rstrip('.')
        raise VastError(f'vast.ai refused this rental{": " + reason if reason else ""}. Nothing was rented.', 409)
    raise VastError('vast.ai did not confirm the rental.', 504)


def _inventory(key):
    """Only a successful inventory can establish that a rental is absent."""
    code, data = call(key, 'GET', '/instances/', base=API_V1)
    items = data.get('instances') if isinstance(data, dict) else None
    if (code != 200 or not isinstance(items, list) or data.get('success') is False
            or any(not isinstance(i, dict) or not str(i.get('id') or '').isdigit() for i in items)):
        raise VastError('LDS could not check the rental. Check the vast.ai console and refresh LDS Cloud.', 504)
    return items


def find_by_label(key, label):
    matches = [str(i['id']) for i in _inventory(key) if i.get('label') == label]
    if len(matches) > 1:
        raise VastError('Several machines share the rental label. Check the vast.ai console.', 409)
    return matches[0] if matches else None


def still_listed(key, machine_id, label=None):
    return any(str(i['id']) == str(machine_id) or (label and i.get('label') == label)
               for i in _inventory(key))


# ── the machine ─────────────────────────────────────────────────────────────

def instance(key, machine_id):
    """The machine as vast.ai describes it, or None once it no longer exists."""
    code, data = call(key, 'GET', f'/instances/{int(machine_id)}/')
    if code == 200 and isinstance(data, dict) and 'instances' in data and data.get('success') is not False:
        inst = data['instances']
        if inst is None or (isinstance(inst, dict) and str(inst.get('id')) == str(machine_id)):
            return inst
    if code == 404:
        return None
    if _refused(code):
        raise VastError('vast.ai refused this key. Create a new key and paste it again.', 401)
    raise VastError('vast.ai did not answer about your machine. Try again in a moment.')


def intended(inst):
    """What vast.ai was asked to make of the machine: running or stopped."""
    return str(inst.get('intended_status') or inst.get('next_state') or '').lower()


def set_state(key, machine_id, state):
    assert state in ('running', 'stopped')
    code, data = call(key, 'PUT', f'/instances/{int(machine_id)}/', {'state': state})
    if code == 200 and isinstance(data, dict) and data.get('success') is not False:
        return
    # A start can wait for a GPU rented to someone else: whatever this answer says, the machine's
    # own intended state tells whether vast.ai took the request.
    if state == 'running' and intended(instance(key, machine_id) or {}) == 'running':
        return
    raise VastError('vast.ai did not ' + ('start' if state == 'running' else 'stop') + ' the machine. '
                    'Try again, or use the vast.ai console.')


def _gone(key, machine_id):
    """Whether vast.ai says so both ways it can be asked. No answer is not a yes."""
    try:
        return instance(key, machine_id) is None and not still_listed(key, machine_id)
    except VastError:
        return False


def destroy(key, machine_id):
    code, data = call(key, 'DELETE', f'/instances/{int(machine_id)}/')
    if code == 404 or (code == 200 and not (isinstance(data, dict) and data.get('success') is False)):
        for seconds in CONFIRM_WAITS:
            time.sleep(seconds)
            if _gone(key, machine_id):
                return
    raise VastError('vast.ai did not confirm destruction. Refresh LDS Cloud or check the vast.ai console.')


def published_port(inst, port):
    entries = (inst.get('ports') or {}).get(f'{port}/tcp') or []
    return (entries[0] or {}).get('HostPort') if entries else None


def open_url(inst, tunnel=None, service='lds'):
    """The machine's LDS, or another service of PORTS, signed in by the portal's own token (what
    vast.ai's Open button does): through ``tunnel`` (lds_tunnel) when there is one, else at the
    machine's own address."""
    host, port, token = inst.get('public_ipaddr'), published_port(inst, PORTS[service]), inst.get('jupyter_token')
    if not token:
        return None
    query = f'/?token={urllib.parse.quote(str(token), safe="")}'
    if tunnel:
        return tunnel + query
    return f'https://{host}:{port}{query}' if host and port else None


TUNNEL_DOMAIN = '.trycloudflare.com'


def _tunnel_entries(data):
    """The portal's quick tunnels as (target, tunnel) pairs, whatever list or mapping holds them."""
    if isinstance(data, dict):
        for key in ('tunnels', 'quick_tunnels', 'quickTunnels', 'data'):
            if isinstance(data.get(key), (list, dict)):
                return _tunnel_entries(data[key])
        if all(isinstance(value, str) for value in data.values()):
            return list(data.items())                       # {target: tunnel}
        data = [dict(value, targetUrl=value.get('targetUrl') or key) if isinstance(value, dict) else value
                for key, value in data.items()]
    pairs = []
    for entry in data if isinstance(data, list) else []:
        if isinstance(entry, dict):
            target = entry.get('targetUrl') or entry.get('target_url') or entry.get('target') or ''
            tunnel = entry.get('tunnelUrl') or entry.get('tunnel_url') or entry.get('url') or entry.get('tunnel') or ''
            pairs.append((str(target), str(tunnel)))
    return pairs


def lds_tunnel(inst, pem, timeout=8):
    """The Instance Portal's trusted HTTPS tunnel to LDS, read fresh: the portal opens a Cloudflare
    quick tunnel per published port at each boot, behind the same token, with a new name each
    time. None when there is none, or the portal does not answer through the pinned certificate."""
    host, port, token = inst.get('public_ipaddr'), published_port(inst, PORTS['portal']), inst.get('jupyter_token')
    if not (host and port and token and pem):
        return None
    try:
        conn = http.client.HTTPSConnection(host, int(port), context=pinned_context(pem), timeout=timeout)
        try:
            conn.request('GET', '/get-all-quick-tunnels',
                         headers={'Authorization': 'Bearer ' + str(token), 'Accept': 'application/json'})
            response = conn.getresponse()
            raw = response.read(1_000_000)
            if response.status != 200:
                return None
            data = json.loads(raw)
        finally:
            conn.close()
    except (OSError, ssl.SSLError, http.client.HTTPException, ValueError):
        return None
    for target, tunnel in _tunnel_entries(data):
        found = urllib.parse.urlsplit(tunnel.strip())
        if (urllib.parse.urlsplit(target.strip()).port == PORTS['lds'] and found.scheme == 'https'
                and (found.hostname or '').endswith(TUNNEL_DOMAIN) and found.path in ('', '/')
                and not found.query and not found.username and found.port is None):
            return f'https://{found.hostname}'
    return None


def pinned_context(pem):
    """TLS that trusts only the machine's own self-signed certificate, pinned at its first answer."""
    context = ssl.create_default_context(cadata=pem)
    context.check_hostname = False
    context.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
    context.verify_flags &= ~ssl.VERIFY_X509_STRICT
    return context


def lds_answers(inst, pem=None, timeout=8):
    """(answers, pem): whether the machine's LDS answers through its portal. The machine's own
    self-signed certificate is pinned the first time and checked afterwards, since the token travels."""
    host, port, token = inst.get('public_ipaddr'), published_port(inst, PORTS['lds']), inst.get('jupyter_token')
    if not (host and port and token):
        return False, pem
    try:
        if pem is None:
            pem = ssl.get_server_certificate((host, int(port)), timeout=timeout)
        context = pinned_context(pem)
        conn = http.client.HTTPSConnection(host, int(port), context=context, timeout=timeout)
        try:
            conn.request('GET', '/api/health?token=' + urllib.parse.quote(str(token), safe=''),
                         headers={'Authorization': 'Bearer ' + str(token)})
            response = conn.getresponse()
            response.read()
            return response.status == 200, pem
        finally:
            conn.close()
    except (OSError, ssl.SSLError, http.client.HTTPException, ValueError):
        return False, pem
