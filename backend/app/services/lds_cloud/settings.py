"""The person's settings and API keys, carried to each machine LDS Cloud prepares, so the person never
types their configuration again on a rented machine (maintainer's rule, 2026-12-13).

What travels: every setting that is a choice of the person, and the API keys of ``COPIED_SECRETS``.
What stays on the computer: what describes the computer (folders, addresses, ports, Python
interpreters, devices, the server's access token, the update source, the plugin list that the cloud
profile carries itself, LM Studio and the local language-model provider, which run there), the
vast.ai key (it pays every rental of the account; the machine has its own) and the LM Studio token.
The ChatGPT subscription session (``data/chatgpt_oauth.json``) is not a setting: its tokens rotate,
and two installations refreshing them log each other out, so it stays too.

The same filter runs on both sides: the computer sends ``from_this_computer()``, and the machine
applies ``portable()`` again to what it receives, so a path or the vast.ai key never lands there.
Values never reach a log, a URL or an error message: only names and counts (``summary``)."""
import json
import re

from ... import config as cfg

# Whole sections that describe the computer.
LOCAL_SECTIONS = frozenset({'server', 'paths', 'aitoolkit', 'plugins', 'updates', 'lmstudio', 'local_llm'})
# Single settings that describe the computer, whatever their name says.
LOCAL_KEYS = frozenset({('comfyui', 'setup_skipped'), ('ollama', 'setup_skipped'), ('canvas', 'external_loras')})
# A setting named like a place, an address, a device or a token describes the computer...
_LOCAL_NAME = re.compile(r'(?:^|_)(?:python|dir|root|path|url|host|port|device|token)$')
# ...except these choices of the person: the Civitai site its links open.
PERSON_KEYS = frozenset({('civitai', 'link_host')})
# The keys that stay: the vast.ai key pays every rental of the account (the machine has its own
# CONTAINER_API_KEY), and LM Studio runs on the computer.
LOCAL_SECRETS = frozenset({'VAST_API_KEY', 'LMSTUDIO_API_KEY'})
# The exact services named in the rental confirmation. New credentials stay local by default.
COPIED_SECRETS = ('GEMINI_API_KEY', 'OPENAI_API_KEY', 'OPENROUTER_API_KEY', 'HF_TOKEN',
                  'HF_CLOUD_TOKEN', 'REDDIT_CLIENT_ID', 'CIVITAI_API_KEY', 'PEXELS_API_KEY')


def local_setting(section, key):
    """True when ``section.key`` describes the computer and stays there."""
    if (section, key) in PERSON_KEYS:
        return False
    return section in LOCAL_SECTIONS or (section, key) in LOCAL_KEYS or bool(_LOCAL_NAME.search(key))


def portable(config, secrets):
    """{'config': {section: {key: value}}, 'secrets': {NAME: value}}: what travels."""
    out = {}
    for section, node in (config if isinstance(config, dict) else {}).items():
        if not isinstance(section, str) or section in LOCAL_SECTIONS:
            continue
        if isinstance(node, dict):              # every section is an object (routes/settings.py)
            kept = {key: value for key, value in node.items()
                    if isinstance(key, str) and not local_setting(section, key)}
            if kept:
                out[section] = kept
    keys = {name: value for name, value in (secrets if isinstance(secrets, dict) else {}).items()
            if name in COPIED_SECRETS and isinstance(value, str) and value.strip()}
    return {'config': out, 'secrets': keys}


def saved_config():
    """config.json as the person saved it: their choices, not this version's defaults."""
    try:
        value = json.loads(cfg._config_path().read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def from_this_computer(kept=None):
    """What this computer sends to a machine it rented. ``kept``: the settings saved with the work of the
    last one, for what the person never chose on this computer."""
    payload = portable(saved_config(), {name: cfg.secret(name) for name in COPIED_SECRETS})
    for section, node in portable(kept, {})['config'].items():
        payload['config'][section] = {**node, **payload['config'].get(section, {})}
    return payload


def summary(payload):
    """Names and counts only: for the preparation status, the answers and the logs."""
    config = payload.get('config') or {}
    return {'settings': sum(len(node) if isinstance(node, dict) else 1 for node in config.values()),
            'keys': sorted(payload.get('secrets') or {})}


def apply_here(payload):
    """On the machine: filter again, then save like Settings does. Plugin sections this version does
    not list are kept in config.json for the plugin installed later in the preparation. Raises
    ValueError with a fixed text, never with a value."""
    clean = portable(payload.get('config'), payload.get('secrets'))
    try:
        cfg.validate_secrets(clean['secrets'])
    except ValueError:
        raise ValueError('A key the computer sent was refused.') from None
    if clean['config']:
        cfg.save_config(clean['config'])
    if clean['secrets']:
        cfg.set_secrets(clean['secrets'])
    return summary(clean)
