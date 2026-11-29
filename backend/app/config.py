"""Config core: layered config.json over DEFAULTS, secrets in .env."""
import copy, json, os, secrets as _secrets, threading, unicodedata
from pathlib import Path
from dotenv import dotenv_values, load_dotenv

LOCAL_USER = 'local'

BACKEND_DIR = Path(__file__).resolve().parent.parent          # backend/
REPO_ROOT = BACKEND_DIR.parent

def _data_dir() -> Path:
    return Path(os.environ.get('LDS_DATA_DIR', str(REPO_ROOT / 'data')))

def data_dir() -> Path:
    """Public accessor for the app's writable data directory (created on demand).
    Where app-managed artefacts live that aren't user datasets — e.g. the dedicated
    Python env the watermark-inpainting installer auto-provisions (data/envs/…)."""
    d = _data_dir()
    d.mkdir(parents=True, exist_ok=True)
    return d

def _config_path() -> Path:
    return Path(os.environ.get('LDS_CONFIG', str(REPO_ROOT / 'config.json')))

ENV_PATH = Path(os.environ.get('LDS_ENV', str(REPO_ROOT / '.env')))
load_dotenv(ENV_PATH)

# REDDIT_CLIENT_ID / CIVITAI_API_KEY / PEXELS_API_KEY: scraping credentials
# (Settings > Scraping & sources). Sources read their env var at request time,
# and set_secrets() stamps os.environ on save, so changes apply without restart.
SECRET_KEYS = ('GEMINI_API_KEY', 'OPENAI_API_KEY', 'OPENROUTER_API_KEY', 'HF_TOKEN',
               'HF_CLOUD_TOKEN', 'VAST_API_KEY', 'REDDIT_CLIENT_ID',
               'CIVITAI_API_KEY', 'PEXELS_API_KEY',
               # LM Studio's optional bearer token. It began life as an ordinary
               # `lmstudio.api_key` config field, which meant config.json held it in
               # clear and GET /api/settings handed it back verbatim — while every
               # other credential in this app is reported as presence only. A token
               # is a secret whatever it unlocks.
               'LMSTUDIO_API_KEY')


def _prefer_env_file_secrets(env_path=None, environ=None) -> list:
    """Make the secrets saved in ``.env`` win over copies the process inherited.

    Settings saves a secret to ``.env`` (``set_secrets``), so the file holds the
    CURRENT value. The ``load_dotenv`` above never overrides a variable that is
    already in the environment, and a launcher that outlives the server hands
    every relaunch the environment IT started with: start.bat's supervisor
    relaunches the backend after an in-app restart with its own snapshot. A key
    replaced in Settings since that snapshot came back stale after the next
    restart — a rotated Hugging Face token answered "could not be
    authenticated" with the right value sitting in ``.env``.

    Only the app's own secrets get this precedence, and only for a non-empty
    line: every other variable keeps the usual rule (the real environment wins
    over ``.env``), and a secret the file does not hold keeps its environment
    value. Returns the names it changed.
    """
    path = Path(env_path) if env_path is not None else ENV_PATH
    target = os.environ if environ is None else environ
    try:
        values = dotenv_values(path) if path.exists() else {}
    except (OSError, UnicodeDecodeError, ValueError):
        return []
    changed = []
    for name in SECRET_KEYS:
        value = values.get(name)
        if value and target.get(name) != value:
            target[name] = value
            changed.append(name)
    return changed


_prefer_env_file_secrets()

# A Krea install saved by a previous release can carry its old *defaults* in
# config.json, so a changed DEFAULTS value alone would never reach it. This
# marker lets us distinguish that one-time profile migration from settings the
# user changes after the new profile is available.
KREA_CALIBRATION_VERSION = 4
_LEGACY_KREA_GROUNDING_PX = 1024.0
_LEGACY_KREA_REF_BOOST = 4.0
_PREVIOUS_KREA_GROUNDING_PX = 512.0
_PREVIOUS_KREA_REF_BOOST = 1.0
_PREVIOUS_KREA_STEPS = 10
# v3 shipped 512 / 0.25 / 8 — a pair that matched NEITHER calibrated profile
# (v1 = 1024/4.0, v2 = 512/1.0): the reference pull had drifted to a quarter of
# v2's. v4 returns to the identity-first pair; see _migrate_krea_calibration.
_V3_KREA_GROUNDING_PX = 512.0
_V3_KREA_REF_BOOST = 0.25
_V3_KREA_STEPS = 8

DEFAULTS = {
    'plugins': {'enabled': {}},
    # host: '127.0.0.1' = this machine only ; '0.0.0.0' = reachable from the LAN
    # (phone, tablet, another PC) — the Settings "Server" card's LAN toggle just
    # flips this. Port defaults to 5050 to match start.bat's default bind (so the
    # Settings port field shows what's actually running, not a phantom mismatch).
    # require_token (default OFF): a home LAN is trusted, so LAN access is open by
    # default — no token to type on a phone. Turn it ON to demand a token from
    # remote devices (access_token is then generated + persisted here so it
    # survives restarts and is copyable from Settings). Loopback never needs it.
    'server': {'host': '127.0.0.1', 'port': 5050, 'require_token': False, 'access_token': ''},
    # Every path here means "'' = the default under DATA_DIR". Storing the
    # resolved path instead would freeze today's disk into config.json and make
    # a later DATA_DIR move silently wrong, so blank stays blank.
    #   cloud_runs_dir     working area of a cloud run (dataset copy, samples,
    #                      logs) — big, and safe to throw away once a run ended.
    #   checkpoints_dir    the DURABLE checkpoint store. Deliberately NOT under
    #                      cloud_runs_dir: the staging cleanup used to be the
    #                      only copy of a never-deployed .safetensors, and
    #                      emptying the trash after it destroyed weights.
    'paths': {'dataset_images_root': '',                       # '' -> DATA_DIR/datasets
              'cloud_runs_dir': '',                            # '' -> DATA_DIR/cloud_runs
              'checkpoints_dir': '',                           # '' -> DATA_DIR/checkpoints
              'video_datasets_dir': ''},                       # '' -> DATA_DIR/video_datasets
    'comfyui': {'api_url': 'http://127.0.0.1:8188', 'base_dir': '',
                'output_dir': '', 'input_dir': '', 'models_dir': '', 'loras_dir': '',
                # setup_skipped (default False): the user consciously chose "continue
                # without ComfyUI" in the Setup wizard. It ONLY makes the Setup step
                # render a neutral "skipped" instead of nagging; it never gates a
                # capability. Setting base_dir annuls it (see settings.put_settings and
                # the DERIVED comfyui.skipped in capabilities.probe), so it can never
                # mask a real error of a configured ComfyUI.
                'setup_skipped': False,
                # Seconds ComfyUI is allowed to spend ANSWERING the /object_info
                # enumeration (the heaviest probe in the app). It is a READ budget
                # only: the connection itself still has to be accepted in
                # `utils.comfyui._OBJECT_INFO_CONNECT_TIMEOUT` seconds, so a ComfyUI
                # that is genuinely OFF never costs this. This has to be a setting
                # rather than a constant because the /object_info payload grows with
                # the number of custom nodes and model files INSTALLED — the richer
                # the install, the longer it takes, which is exactly why the old
                # hardcoded 8 s broke the people who had invested the most in their
                # ComfyUI (reported by j_o_e_l. on Discord, who measured ~15 s on his
                # own install). Clamped to 5-300 by utils.comfyui.object_info_timeout().
                'object_info_timeout_s': 45,
                # Local generation is queued serially; this is a queue budget,
                # not the number of images rendered simultaneously.
                'local_queue_limit': 1000,
                # Per submitted ComfyUI prompt. Zero removes the elapsed-time
                # deadline; cancellation and worker-health checks still apply.
                'generation_timeout_minutes': 15,
                'repair_timeout_minutes': 5,
                'improve_timeout_minutes': 30},
    # Factors preserve each operation's existing budget (including batch-size
    # allowances). They apply at execution/transport boundaries, not to polling
    # intervals, retry counts or the grace period after an explicit Stop.
    'timeouts': {'processing_multiplier': 1.0, 'network_multiplier': 1.0},
    'ollama': {'url': 'http://127.0.0.1:11434', 'vision_model': 'huihui_ai/qwen3-vl-abliterated:8b-instruct',  # -instruct, NOT ':8b' (=thinking): see get_vision_model()
               # How many vision calls a bank pass keeps in flight. 4 is the
               # measured knee; see services/vision_pool.py for the numbers.
               'vision_concurrency': 4,
               # Seconds an ISOLATED vision call may keep the model resident when
               # nothing else wants the GPU (0 = always unload, the old
               # behaviour). See services/vision_keepalive.py.
               'vision_keep_warm_seconds': 120,
               # setup_skipped (default False): the user consciously chose "continue
               # without Ollama" in the Setup wizard — the same shape as
               # comfyui.setup_skipped above. It ONLY makes the Setup step render a
               # neutral "skipped" instead of blocking; it never gates a capability,
               # and the per-feature gates (framing, head-crop, Describe/Enhance) keep
               # reading the live probe. A REACHABLE Ollama annuls it (the DERIVED
               # ollama.skipped in capabilities.probe), so it can never mask a real
               # error of a running Ollama — a stopped one has nothing to error on.
               'setup_skipped': False},
    # Which local LLM serves captioning, framing, head-crop and the prompt helpers.
    # Default 'ollama' so every existing install behaves exactly as before — this
    # setting only ever ADDS a second door. The per-dataset `captioning.backend`
    # value 'ollama' keeps its stored spelling (it lives in user databases) and now
    # means "the configured local provider"; see docs/guide/settings-reference.md.
    'local_llm': {'provider': 'ollama'},          # 'ollama' | 'lmstudio'
    # LM Studio speaks an OpenAI-compatible API plus two native ones. Measured on
    # 0.4.23 rather than assumed: images go in as the STANDARD data: URI (bare
    # base64 is rejected with "Invalid url."), residency reads from
    # /api/v1 `loaded_instances` or /api/v0 `state`, and /api/v1/models/unload
    # genuinely frees the card. An empty vision_model means "whatever is loaded".
    'lmstudio': {'url': 'http://127.0.0.1:1234',
                 'vision_model': '',
                 # Same meaning and defaults as the ollama.* pair above, read per
                 # provider by vision_llm so the Settings dials are never inert.
                 'vision_concurrency': 4,
                 'vision_keep_warm_seconds': 120},
    'aitoolkit': {'dir': '', 'datasets_dir': '', 'output_dir': '', 'hf_home': '',
                  # Explicit interpreter for installs without venv/.venv
                  # (conda, uv, system python). Empty = auto-detect.
                  'python': ''},
    # `enabled` is the ENGINE CATALOG as well as the default selection: adding an
    # engine here is what makes it reach existing installs (see _merge_new_engines
    # and LEGACY_KNOWN_ENGINES below). `known` is not a setting — it is the ledger
    # of which engines the app offered the last time the user picked, written by
    # save_config; [] means "no ledger yet".
    'engines': {'default': 'klein',
                'enabled': ['klein', 'krea'],
                'known': [],
                # chatgpt_auth: 'auto' = subscription when connected, else API key.
                'chatgpt_auth': 'auto',            # auto|api|subscription
                # The Codex ROUTER model of the subscription lane — NOT the image
                # model. The image model of the API-key lane is
                # engines.chatgpt_image_model (below); the subscription lane
                # renders on whatever OpenAI's image_generation tool serves that
                # plan (gpt-image-2 today) and takes no model from us. Two
                # different settings — never merged.
                'chatgpt_subscription_model': 'gpt-5.4-mini',
                # OpenRouter reaches the SAME upstream models as the two other
                # API engines through one account, so the slug is free text: its
                # catalogue moves fast and a renamed/retired model must never
                # require a new release. Default = the Nano Banana weights.
                'openrouter_model': 'google/gemini-3-pro-image',
                # Nano Banana / ChatGPT image models. Free text for the same
                # reason as OpenRouter's, but DEFAULTED TO BLANK, unlike it:
                # NANOBANANA_MODEL and CHATGPT_IMAGE_MODEL environment variables
                # already existed and some installs set them. A literal default
                # here would be a non-blank cfg.get() that silently outranked
                # that env var. Blank means "not chosen", so the documented
                # order holds: setting > environment variable > built-in default
                # (services/nanobanana.DEFAULT_MODEL and
                # services/chatgpt_image.DEFAULT_IMAGE_MODEL).
                'nanobanana_model': '',
                'chatgpt_image_model': ''},
    'captioning': {'backend': 'auto'},                         # auto|joycaption|ollama|none
    # 📥 What happens to a photo the moment it enters a dataset. Until now this
    # was two hardcoded numbers with no sentence anywhere saying they existed
    # (reported by Qeeyana on Reddit: "images added to dataset are automatically
    # normalized to 1024. Why? Let me choose not to.").
    #
    # max_side: longest side kept, in px, when a WebP normalization mode is
    #   explicitly selected. 0 = store at the original size. Whatever the value,
    #   the ceiling below applies: it is a format limit, not a preference.
    # encoding: 'preserve' (the shipped default) keeps supported static source
    #   bytes exactly as supplied: JPEG, PNG, WebP or BMP. 'standard' (WebP q92),
    #   'high' (WebP q100) and 'lossless' (lossless WebP) remain opt-in legacy
    #   normalization modes. `max_side` deliberately does not affect `preserve`:
    #   training creates its own disposable PNG staging copy at launch, so an
    #   import must not throw away the user's master first.
    #
    # Applies to the dataset INGEST lanes only (photo import, kohya ZIP/folder
    # merge, scrape-to-dataset). It does not touch generated images, the ≤2048
    # copies handed to a generation API, or an image the user already curated.
    'dataset_import': {'max_side': 1024, 'encoding': 'preserve'},
    # 🛡️ The shared image INPUT budget — how big a source file any lane is
    # allowed to decode. Not a dataset-import preference: dataset import, ZIP
    # and scrape ingest, Bank scan and thumbnails, edits, ComfyUI staging and
    # Ollama vision all read these two numbers, so an image that can be
    # imported can also be looked at.
    #
    # It is a MEMORY guard, so it is reasoned in decoded bytes: 3 B per RGB
    # pixel, 4 B per RGBA pixel, and an edit or analysis pass can hold a second
    # copy at once. The shipped 64 Mi-pixels is ~192 MiB for one RGB decode
    # (~256 MiB RGBA) and ~384-512 MiB with a working copy — room for every
    # current phone/35 mm master (61 MP = 57 Mi-pixels) and for panoramas,
    # which the previous hardcoded 16 Mi-pixels / 8192 px refused.
    #
    # 0 on either key = NO limit for that dimension. The app then also stops
    # capping Pillow's own decompression-bomb threshold, so a malformed or
    # hostile file can be decoded until it exhausts memory. That is a real
    # trade, offered rather than imposed; the Settings card says so.
    'image_input': {'max_side': 16384, 'max_pixels': 64 * 1024 * 1024},
    'training': {'default_family': 'zimage'},
    # Empty slots discover compatible local assets; explicit pins remain visible
    # as missing when moved, rather than silently choosing another model.
    'studio_models': {
        'moss': {'diffusion_model': '', 'text_encoder': '', 'vae': ''},
        'flux': {'diffusion_model': '', 'text_encoder': '', 'text_encoder_2': '', 'vae': ''},
        'anima': {'diffusion_model': '', 'text_encoder': '', 'vae': ''},
        'qwenimage21': {'diffusion_model': '', 'text_encoder': '', 'vae': ''},
    },
    # Concept face masking (opt-in per dataset, Advanced training options). Both
    # knobs are exposed because NOBODY has measured the right value: no public A/B
    # of a concept LoRA trained with vs without face masking exists, so shipping a
    # frozen number would be a guess dressed as a default.
    #
    # `expand`: how far the detected FACE box is grown to become a HEAD box.
    # InsightFace returns eyes-to-chin; untouched it leaks jaw, hair and neck.
    # 2.0 is the only published default for this exact chain (ai-toolkit-perceptual's
    # face_suppression_expand, documented "1.8-2.0 = full head coverage").
    #
    # `min_weight`: the loss weight left INSIDE the mask (ai-toolkit maps black ->
    # mask_min_value). NOT zero, on purpose, and the floor below is not cosmetic:
    #   - a zero-weight region is not "ignored", it is unpenalised — the model may
    #     put anything there at no cost (OneTrainer discussion #347: phantom limbs,
    #     edge artefacts), and the only published sweep of this knob (SECourses, 9
    #     runs) reports "anatomically disproportional" output below 0.1;
    #   - ai-toolkit divides the mask by its own mean (SDTrainer), so an image
    #     masked edge to edge at exactly 0.0 divides by zero -> NaN loss -> dead run.
    'face_mask': {'expand': 2.0, 'min_weight': 0.1},
    # Cloud GPU training (vast.ai). Everything has a sane default: the only
    # required user input is the VAST_API_KEY secret. Values here are knobs
    # for power users / for adjusting after the real-world smoke test.
    'cloud': {
        # Official vast.ai "Ostris AI Toolkit" template (smoke-validated
        # 2026-07-12): publishes the UI behind the pod's Caddy proxy on 18675
        # and generates the per-instance auth token. Clearing this falls back
        # to a raw-image launch using `image`/`onstart` below.
        'template_hash': '471ed5903d8cdb8e63b0d0e50f6cd519',
        'ui_port': 18675,              # container port the UI is reachable on (Caddy proxy)
        # Raw-image fallback only — BUT the tag also names the ai-toolkit commit
        # the dense (full-transformer) recipe's supported/refused verdicts were
        # read against. Bumping it means a different trainer: re-read the lever
        # comments in services/lora_training.py first (a test enforces the pin).
        'image': 'vastai/ostris-ai-toolkit:4625406-2026-07-12-cuda-12.9',
        # The VIDEO lane's pods override the template with THIS tag instead.
        # Two pins, deliberately independent: the face lane's tag above names
        # the ai-toolkit commit its dense-recipe verdicts were read against and
        # must not move casually, while the video lane needs an ai-toolkit from
        # 2026-08-03 or later — that is when the `minimax_h3` architecture
        # landed, and a pod on the older tag refuses the job AFTER the rental.
        # A SECOND date now rides on this pin: from 2026-08-06 the image can also
        # load H3's training adapter, which is upstream's own default recipe. The
        # job builder reads the date out of this tag rather than assuming it, so
        # moving the pin backwards silently drops the recipe instead of arming
        # something the image cannot run.
        'video_image': 'vastai/ostris-ai-toolkit:da79ebc-2026-08-27-cuda-12.9',
        'max_price_per_hour': 0.80,    # background safety cap on offer price, $/h
        'offer_scan_limit': 100,       # offers fetched when listing GPU speed tiers
        'pod_overhead_minutes': 35,    # boot+model download+quantize (measured ~40 min live), in cost estimates
        'max_concurrent_runs': 1,      # simultaneous cloud pods; raise in Settings
        'min_inet_down_mbps': 400,     # skip hosts too slow to pull the 7 GB image
        'min_disk_bw_mbps': 500,       # skip hosts too slow to EXTRACT it (frozen 'loading')
        'min_reliability': 0.98,       # vast reliability floor (0.95 let a dead host through)
        # Offer trust filters. verified_only=True preserves the historical
        # behaviour; Secure Cloud is Vast's `datacenter` tier and is opt-in
        # because it usually narrows the marketplace and raises the price.
        'verified_only': True,
        'secure_cloud_only': False,
        'host_blacklist_days': 3,      # skip hosts whose pod never became ready
        # A host killed while it was still VISIBLY booting (see boot_budget below)
        # was slow, not broken: it is skipped for hours, not days, so a bad night
        # on one uplink does not silently shrink the marketplace for three days.
        'slow_boot_blacklist_hours': 6,
        # Boot is guarded by the same two clocks as the pre-step-1 phase below.
        # ready_timeout is IDLE time — rearmed every time the pod shows a boot
        # fact it had never shown before (a new vast status, the UI port getting
        # published, a moving host progress line), so a pod honestly pulling a
        # 26 GB image is never cut; boot_budget is the ABSOLUTE ceiling on the
        # phase, so a host too slow to ever finish still dies fast (0 = none).
        'ready_timeout_minutes': 25,   # no boot progress at all past this -> kill
        'boot_budget_minutes': 90,     # hard ceiling on the whole boot phase
        'max_runtime_minutes': 480,    # safety net (stall watchdog is the first line): hard stop past this
        'stall_timeout_minutes': 30,   # no step progress past this -> rescue + kill
        # Before step 1 the pod is fetching the base model. Two clocks guard it:
        # first_step_timeout is IDLE time — rearmed every time the pod's log
        # reports more downloaded bytes, so an honestly slow download is never
        # cut; download_budget is the ABSOLUTE ceiling on that phase, so a host
        # too slow to ever finish still dies well before the runtime cap
        # (0 = no ceiling, runtime cap is then the only backstop).
        'first_step_timeout_minutes': 45,  # no step 1 AND no new bytes past this -> kill
        'first_step_download_budget_minutes': 180,  # hard ceiling on the pre-step-1 phase
        # Out-of-monitor freeze watchdog: a training run whose own monitor stopped
        # reporting for this long is terminated by the supervisor (0 = only warn
        # in the UI, never cut). Slow-by-design phases (boot/download) are
        # never judged on this value -- they get a fixed 2 h floor.
        'freeze_watchdog_minutes': 45,
        # ... and the dataset upload's own version of it. Not a budget for the
        # transfer (a 24 GB dataset may legitimately take hours) but the time
        # allowed with NO byte at all reaching the pod. 0 = never cut.
        'upload_stall_minutes': 25,
        'unreachable_grace_minutes': 6,  # tolerated mid-run network blackout before giving up on the pod
        'monthly_budget_usd': 0,       # 0 = unlimited; launches blocked past this
        'disk_gb': 60,                 # instance disk (base model + dataset + checkpoints)
        # The VIDEO lane rents its disk separately, and the number is not a
        # preference. Its base is an order of magnitude larger than the face
        # lane's — MiniMax H3's four Comfy repack files measure 42.5 GB, read
        # off the Hub API — and the way they LAND costs more than they weigh:
        # the pod pulls them through Xet, which fetches chunks and then
        # reconstructs the file, so for a while both exist (watched live on run
        # #166: "downloading bytes 20.7GB" and "reconstructing file 5.97GB /
        # 21.0GB" on the same file, at the same time). The largest weight
        # transiently costs about twice itself, on top of everything already
        # down: the pod read 42 GB with the base in place, and roughly 52 GB at
        # the peak of the second file. Against 60 GB that is single-digit
        # headroom for the latent cache this arch writes to disk, the dataset
        # and the saves — and the dense lane has already lost runs to
        # "[Errno 28] No space left on device". Floored in code like that
        # lane's, so a config frozen before this key existed cannot undercut it.
        'video_disk_gb': 120,
        # min_vram_gb is per family, not variant. flux2klein uses 32: its 9B
        # model (32-48 GB) is the main cloud option, and a 32 GB pod also trains
        # 4B successfully; the reverse is not true.
        # video covers the entire video-dataset lane with low_vram OFF, avoiding
        # paid PCIe shuttling. Weights therefore remain resident: MiniMax H3's
        # pruned int8 transformer is about 21 GB plus a 16 GB nvfp4 text encoder,
        # and Wan 2.2 A14B holds two experts. The previous 24 GB fallback rented
        # pods that could only run out of memory after payment.
        'min_vram_gb': {'zimage': 24, 'sdxl': 16, 'krea': 24, 'flux2klein': 32,
                        'video': 48},
        # Compute capability floor, per family, as vast reports it: 750 Turing,
        # 800 Ampere, 900 Hopper, 1200 Blackwell. Only 'video' has one, and it
        # is not a performance preference — every video job this app writes
        # trains in bf16, and on Turing bf16 is not slow, it is missing. The
        # entry exists because that is precisely where the cheapest offer sits:
        # a 48 GB Quadro RTX 8000 at $0.261/h undercuts the next board by a
        # factor of three, so "cheapest above the floors" reaches for the one
        # card in the list that cannot run the recipe. Families absent from
        # this map send no predicate at all and keep the offer pool they were
        # measured against.
        'min_compute_cap': {'video': 800},
        # Dedicated dense Krea 2 lane.  A full-transformer checkpoint is ~26 GB
        # and training keeps the official base, working weights/caches and the
        # save side by side; it must never inherit the 24 GB / 60 GB LoRA lane.
        # Price and runtime deliberately keep using the regular cloud knobs so
        # operators can tune those two policy limits in one place.
        'full_transformer': {
            'min_vram_gb': 80,
            'disk_gb': 200,
            # HF is eventually consistent and ai-toolkit may finish just before
            # the uploaded files become visible through the Hub listing API.
            # Verification is bounded: exhaustion keeps the paid pod for manual
            # recovery instead of declaring success or destroying the only copy.
            'verification_attempts': 3,
            'verification_retry_seconds': 5,
            # Private Hugging Face storage the delivery needs, checked BEFORE a
            # pod is rented (run #146 died at step 2750/3000 on a 403 "private
            # repository storage limit reached"). 0 = infer the allowance from
            # the plan documented by Hugging Face (100 GB free / 1 TB PRO) —
            # an ESTIMATE: the Hub publishes no quota endpoint, and the observed
            # refusal came well below the documented free figure. Set the real
            # number here to make the pre-check exact. Never a hard lock: the
            # refusal is confirmable ("Train anyway").
            'private_storage_limit_gb': 0,
            # Headroom on top of checkpoint × saves kept (model card, licence,
            # a push that lands exactly on the ceiling still fails).
            'storage_margin_gb': 20,
            # 0 = size one dense checkpoint from what past runs really delivered
            # (their persisted Hub integrity proof), else ~26 GB.
            'checkpoint_size_gb': 0,
            # Where a full model is delivered: 'both' (default) downloads it to
            # this computer FIRST, proves it, and only then backs the master up
            # to the private Hugging Face repository; 'local' skips the backup
            # (and with it the ability to continue that run later); 'hub' is the
            # historical Hugging-Face-only delivery. The order is the point: a
            # full private quota can no longer end a training, because nothing
            # is pushed while it trains.
            'delivery': 'both',
            # Free space to leave on the checkpoint volume on top of the
            # delivery itself, checked before the pod is rented.
            'local_disk_margin_gb': 15,
            # Ceilings for the two pod-side Hugging Face transfers (backing the
            # master up, and pulling it back when continuing a run).
            'hub_push_budget_seconds': 3600,
            'hub_fetch_budget_seconds': 3600,
        },
        'onstart': '',                 # raw-image fallback: optional startup command
    },
    'face_scoring': {'python': '', 'models_root': '', 'green': 0.50, 'orange': 0.45},
    # 🗃️ Image bank triage thresholds. Raw scores are persisted per image;
    # these thresholds only drive the FLAGS computed at read time — so tuning
    # them re-sorts an already-scanned bank instantly, no rescan needed.
    # sharpness_min: Laplacian variance below this = flagged blurry. ⚠️ On the
    #   CURRENT scale — the p90 of per-tile variances (image_quality.py), not the
    #   classic whole-frame "~100 rule of thumb" the old default came from.
    #   Measured on a real 36 921-image bank: genuinely sharp photos score
    #   ~4 000-9 600, a visible gaussian blur (r≈1.5) lands at ~170-920, a frank
    #   blur (r≈2.5) at ~20-150 — and the LOWEST score in the whole bank was
    #   103.9, so the old 100 could not flag a single image. 150 catches frank
    #   blur only; raise it (the 🎚 threshold panel) to be pickier.
    #   noise_max: residual std above this = flagged noisy.
    # uniformity_min: grayscale std below this = flagged flat/uniform (solid
    #   colors, empty screenshots). dup_distance: dHash Hamming distance (same
    #   64-bit hash as dataset imports) at or under which two images group as
    #   near-duplicates. min_side: smaller side under this = flagged small
    #   (mirrors the dataset import guard: trainers only downscale).
    # face_threshold: cosine similarity at or above which two faces are the
    #   same person when clustering the bank by subject.
    # aesthetic_min: LAION aesthetic score (~1..10) below which an image is flagged
    #   'low_aesthetic' — the "keep the nice ones" cut of a mixed dump.
    # nsfw_max: NSFW probability (0..1) above which is_nsfw is flagged, to split a
    #   mixed SFW/NSFW dump.
    # style_threshold: cosine similarity on the CLIP image embeddings at or above
    #   which two images share a visual STYLE when clustering by style.
    # semantic_dup_threshold: cosine similarity on the SAME CLIP embeddings at or
    #   above which two scored images are flagged a SEMANTIC near-duplicate (stage 2:
    #   crops / re-compressed variants of the same shot a dHash misses). Higher than
    #   style_threshold on purpose — a crop is far closer than merely "same style".
    'bank': {'sharpness_min': 150.0, 'noise_max': 15.0, 'uniformity_min': 12.0,
             'dup_distance': 8, 'min_side': 768, 'face_threshold': 0.45,
             'aesthetic_min': 5.0, 'nsfw_max': 0.5, 'style_threshold': 0.6,
             'semantic_dup_threshold': 0.96,
             # detail_min: effective resolution (0..1 of the stored size) below
             #   which an image is flagged 'soft_detail' — its pixels promise more
             #   picture than they deliver. 0.72 was picked on a real 36 000-image
             #   bank: it selects the softest ~3%, and sits below the 10th
             #   percentile of images measured to be genuinely full-resolution, so
             #   a sharp photo does not trip it. Raise it to be pickier.
             'detail_min': 0.72,
             # bars_max: fraction of the frame allowed to be flat black letterbox
             #   before the 'bars' flag. 0.04 ~ a thin band; it caught ~4% of the
             #   reference bank (screenshots of videos, padded stills).
             'bars_max': 0.04},
    'masks': {'python': ''},
    # 🔳 The burned-in-text reader (RapidOCR on CPU onnxruntime), used by the
    # video lane's safe-zone pass. Blank = the app's own interpreter, which is
    # where Setup installs it: the extra is small (an ONNX runtime the app
    # already ships for face scoring and masks, plus ~16 MB of bundled PP-OCR
    # weights) and drags no torch, so it does NOT need an environment of its own
    # the way the detector and the scorer do. The override exists for the user
    # who already keeps a CPU-ML interpreter and would rather not have a second
    # copy of onnxruntime.
    'video_text': {'python': ''},
    # Bank ✨ Score pass interpreter (CLIP aesthetic/NSFW stack). Auto-provisioned
    # by the bank_scoring installer into its own venv — declared here so a
    # full-config Save round-trips it instead of failing "unknown config section".
    # text_search_idle_minutes: how long the 🔤 text-search encoder stays warm
    #   after its last query. Loading CLIP costs ~8 s; encoding a phrase costs
    #   ~20 ms — so the worker is kept alive to make a refine-and-retry session
    #   instant, and reaped afterwards because it holds ~2.4 GB of RAM. 0 means
    #   "never stay warm": every distinct query pays the ~8 s load, which is the
    #   right trade on a memory-tight machine.
    'bank_scoring': {'python': '', 'text_search_idle_minutes': 10},
    # 🗣 Which checkpoint writes the video captions. A SETTING rather than a
    # constant because the choice is not a preference: a model that describes
    # what it sees in evasive terms produces captions that are about something
    # slightly other than the footage, and a LoRA trained on those learns to look
    # away too — with nothing in the output to reveal it. Empty = the shipped
    # default, so an install that sets nothing captions exactly as before.
    # Any checkpoint of the same architecture works; see settings-reference.
    # style: which PROMPT writes the captions — 'standard' (default, the shipped
    #   wording) or 'plain', which grants explicit permission to name what is on
    #   screen. Measured to matter MORE than the checkpoint: asked the standard
    #   way, even an uncensored model describes around explicit footage, and the
    #   base model asked plainly outperformed it. A caption that talks around its
    #   subject teaches the trained model to look away. Empty = 'standard'.
    # tokenizer_dir: folder holding umT5's spiece.model, so captions are measured
    #   in the Wan encoder's OWN tokens (it truncates past 512 in silence) rather
    #   than estimated from words. Empty = found in this machine's HF caches when
    #   an umT5 snapshot is there, else estimated and labelled as such.
    # backend: which ENGINE captions video — '' (auto: LDS's own transformers
    #   worker when the Score interpreter can run it, else the local LLM the
    #   user already operates), 'transformers', or 'local_llm'. Which local
    #   server and which model are NOT new settings: local_llm.provider and the
    #   provider's vision_model already say it for the image passes.
    # motion_model: which local LLM writes or enriches the ✨ Motion field in
    #   the Video Test Studio (empty = the provider's own vision model). Its own
    #   key because it answers a different question from the image passes' one:
    #   a user who tunes the writer must not re-point the captioner.
    'video_caption': {'model': '', 'style': '', 'tokenizer_dir': '',
                      'backend': '', 'motion_model': ''},
    # Optional second semantic space for Image Bank. Its interpreter is recorded
    # separately so ✨ Score may borrow a user's CUDA Python without making the
    # SigLIP2 installer mutate that environment. Existing configs without this
    # key retain the historical bank_scoring.python fallback at runtime. The
    # aesthetic MLP is CLIP-specific, while SigLIP2 powers only semantic
    # search, selection, coverage and near-duplicate grouping. Weights are
    # installed explicitly in Setup and inference is local-files-only, so
    # selecting it can never trigger a surprise 1.5 GB download.
    #
    # The cosine distribution is not CLIP's. Keep its duplicate calibration in
    # this separate section so SigLIP2 cannot retune historical CLIP Banks.
    'bank_semantic': {
        'python': '', 'models_root': '', 'device': 'auto',
        'siglip2_semantic_dup_threshold': 0.97,
    },
    # fp8 quantization runs `fp8_export.py` in a SUBPROCESS, because it needs
    # torch + safetensors and this app deliberately installs without them
    # (gigabytes). Empty -> the same interpreter ✨ Score uses, then ai-toolkit's,
    # then the app's own. Never imported in-process: doing so shipped a feature
    # that could not run at all on a real install.
    'quantize': {'python': ''},
    # Watermark inpainting (simple-lama-inpainting, extra ML). Dedicated key so a
    # user can override it, but defaults empty -> reuse the same ML interpreter as
    # rembg/insightface (masks.python) then sys.executable. Never imported in-process.
    # allow_crop (default True = the shipped behaviour): when False the auto-routing
    # NEVER crops a border mark — it repaints it instead (LaMa/Klein per the chosen
    # engine). A persisted user preference (Settings ▸ Watermark inpainting AND the
    # batch Clean bar both edit it); the review lightbox can still override it per image.
    'watermark': {'python': '', 'device': 'auto', 'allow_crop': True},  # auto|cuda|cpu
    # 🧽 The KLEIN clean's own three dials, on BOTH surfaces (bank panel and the
    # dataset Clean bar write the same keys through, exactly like the scan dials
    # next to them). Its own section rather than three more keys under
    # `watermark` above, because none of them touches LaMa: that section is the
    # LaMa device plus a routing preference, and folding a Klein prompt into it
    # would make `watermark.*` mean two engines.
    # klein_prompt: the instruction Klein is actually sent when it re-renders the
    #   whole photo. Empty = the shipped three words (watermark_klein
    #   .KLEIN_CLEAN_PROMPT, 'remove watermark'), which are deliberately short —
    #   the long reconstruction sentence belongs to the ✦ Repair lane, and asked
    #   to clean a whole photo Klein answers the short instruction better. This
    #   is NOT the repair prompt and must never be routed into it: inside
    #   inpaint_watermark_klein the `prompt` argument is the LANE SWITCH (given →
    #   crop repair, empty → this clean), so the clean's editable text travels as
    #   its own `klein_prompt` argument and only ever reaches _clean_full_frame.
    # klein_max_mp: how large the frame handed to Klein may be, in megapixels —
    #   the cap that used to be the fixed KLEIN_MASK_MAX_MP. Clamped to
    #   [0.5, 4.0]; default 2.0. Higher regenerates finer detail (the render is
    #   what the file becomes on this lane — nothing is composited back) and
    #   costs VRAM and time roughly with the pixel count: 4 MP is twice 2 MP's
    #   work per step and fits a 24 GB card, and it is a poor trade on a card
    #   that is also holding ComfyUI and a training run. Never MAGNIFIES: a photo
    #   already under the cap goes at its own size, so raising this changes
    #   nothing for small images.
    # klein_output: what dimensions the cleaned file ends up with. 'original'
    #   (default, and what shipped) resamples the render back to the file's own
    #   size, so a clean never changes the shape of a dataset image. 'render'
    #   writes the render as it came back — no second resample, so a photo above
    #   the cap keeps the detail the resample would soften, and THE FILE CHANGES
    #   DIMENSIONS. Every surface that offers it says so.
    'watermark_clean': {'klein_prompt': 'remove watermark', 'klein_max_mp': 2.0,
                        'klein_output': 'original'},
    # 🔤 Find text (bank + dataset). score_min: the OCR confidence a line must
    # carry to become a repaint zone — the launch window's Sensitivity slider
    # writes it through. 0.5 is the engine's conventional floor (the video
    # lane's TEXT_SCORE_MIN); lower catches fainter/stylised lettering at the
    # cost of false zones. Read by BOTH surfaces so one slider rules them.
    'text_scan': {'score_min': 0.5},
    # 🚩 Dedicated watermark DETECTOR (optional extra: a SigLIP2 classifier that
    # ranks + a Grounding DINO pass that locates). When installed, the Find pass
    # uses it instead of asking the vision model image by image; when not, nothing
    # changes and the vision model still does the work.
    # python: its interpreter. Empty = reuse the bank-scoring environment (which
    #   already has torch + transformers) and then the app's own — so a normal
    #   install simply probes ✗ and keeps the vision-model path.
    # models_root: where the ~0.9 GB of weights live. Empty = data/models/watermark_detect.
    # threshold: the classifier score at or above which an image is FLAGGED.
    #   0.94 is MEASURED, not a guess, and it is nowhere near the 0.5 a
    #   probability normally implies: this model's scores are compressed hard
    #   against 1, so on a 110-image hand-labelled sample of a real 29 759-image
    #   bank, 0.5 flagged 52 of the 55 CLEAN images while 0.94 flagged none of
    #   them and still caught 54 of the 55 marked ones. Raise it toward 0.96 to
    #   miss more rather than crop anything by mistake; lower it toward 0.92 to
    #   catch the faintest marks and hand-check a few clean images.
    # device: auto|cuda|cpu, same meaning as the inpainting device.
    # locate: run the second (localisation) model on flagged images. Off = images
    #   are flagged with NO box, which the crop/inpaint levels cannot route on —
    #   only worth it to save time on a bank you intend to filter, not clean.
    # backend: WHICH route 🧽 Find watermarks takes, on BOTH surfaces (bank and
    #   dataset). 'auto' = the detector when its extra is installed, the vision
    #   model otherwise — which is exactly what the bank has always done, so
    #   'auto' changes nothing anywhere. 'detector' / 'vision' pin one route; a
    #   pinned 'detector' with no extra installed does NOT fail, it runs the
    #   vision route and SAYS so (see watermark_detector.resolve_backend).
    'watermark_detect': {'python': '', 'models_root': '', 'threshold': 0.94,
                         'device': 'auto', 'locate': True, 'backend': 'auto'},
    # 🎬 Shot-boundary detection for the video bank (TransNetV2). Declared here so
    # a full-config Save round-trips these keys instead of failing "unknown config
    # section" — the same reason bank_scoring is declared above.
    # python: its interpreter. Empty = reuse the bank-scoring environment, which
    #   already carries torch; a second copy would cost the user ~2.5 GB for
    #   nothing. Then the app's own, which simply probes unavailable.
    # threshold: the detector's cut probability at or above which a frame is a
    #   boundary. 0.5 is the reference implementation's own default and is NOT a
    #   measured value for this app's material — lower it to cut more finely on
    #   soft transitions, raise it if dissolves are being split into fragments.
    # min_shot_frames: shots shorter than this are DROPPED, not merged into a
    #   neighbour — merging would silently move that neighbour's boundary, and a
    #   boundary is the one thing the whole lane is built to get right. 5 rejects
    #   a stray flash cut while leaving real rapid montages intact. Also not a
    #   measured constant; no labelled sample of "too short" exists yet.
    # device: auto|cuda|cpu. The network runs on 48x27 frames, so it is never the
    #   bottleneck — decoding is. CPU is a perfectly reasonable choice here, and
    #   it leaves the GPU free for captioning and training.
    'shot_detect': {'python': '', 'threshold': 0.5, 'min_shot_frames': 5,
                    'device': 'auto'},
    # 🎬 Video bank quality cuts (wave 2). ALL None by default — a cut that has
    # not been chosen filters NOTHING. That is a decision, not an omission: the
    # published thresholds measurably do not transfer between corpora (the public
    # motion floor lands at the 7th percentile of this machine's own test bank),
    # so shipping one as a default would silently gut some users' banks. The
    # dry-run endpoint exists precisely so a user picks cuts against their OWN
    # distribution. Raw scores persist; flags are recomputed at read time, so
    # changing any of these re-sorts every bank instantly, no rescan.
    # Quality cuts of the 🎬 video bank — all None, because published thresholds
    # measurably do not transfer between corpora. See video_metrics.THRESHOLD_KEYS
    # for the canonical list; anything missing here still reads as None.
    # watermark_max is the ONE cut here that ships with a number, and the reason
    # is that it is not a corpus statistic. Motion and sharpness are properties
    # of someone's footage (which is why the published defaults land at the 7th
    # percentile of this machine's bank); a watermark score is a CLASSIFIER's
    # probability, calibrated with the model itself — so the image lane's
    # measurement transfers where a motion floor does not. 0.94 is that
    # measurement (see watermark_detect.threshold above: 110 hand-labelled images
    # of a 29 759-image bank; 0.94 flagged none of the 55 clean ones and still
    # caught 54 of the 55 marked ones). Set it to null to flag nothing.
    #
    # duplicate_threshold is a COMPUTE-time setting, not a read-time cut, which is
    # why it is not in video_metrics.THRESHOLD_KEYS: changing it means re-running
    # the ✂ Duplicates pass (instant — it re-reads the vectors 🔎 Search cached,
    # no GPU). 0.96 is inherited from the image lane's semantic near-duplicate cut
    # over the SAME CLIP space (bank.semantic_dup_threshold); no video-pair
    # calibration exists yet, and video_clip_dedup says so out loud.
    #
    # aesthetic_floor is empty like the footage cuts and NOT numbered like
    # watermark_max, even though it too reads a model rather than your material.
    # The difference is what the model answers: a watermark score is a
    # probability calibrated with the classifier, while the LAION head returns a
    # TASTE rating on a 1..10 scale whose useful cut depends on the corpus — the
    # published references (4 casual, 4.75 strict) were chosen to filter a web
    # crawl, and a shelf of deliberately-shot rushes sits far above both. They
    # ride in the panel as a hint, which is where a reference belongs; a default
    # would be this app deciding what is beautiful.
    'video_bank': {'min_duration_s': None,
                   'motion_floor': None, 'motion_ceiling': None,
                   'luma_floor': None, 'freeze_max': None,
                   'sharpness_floor': None,
                   'watermark_max': 0.94,
                   'aesthetic_floor': None,
                   # 🔳 The safe zone's three cuts, all empty for the same reason
                   # the footage cuts above are. Bands and burned text are
                   # properties of SOMEBODY'S FOOTAGE, not of a classifier: a
                   # 2.35:1 film legitimately carries 12 % of bands, a subtitled
                   # documentary is a perfectly good LoRA source if the subtitles
                   # get cropped, and the published figures (the image bank's own
                   # measured 0.04 for bars on stills; HunyuanVideo 1.5 keeping
                   # only clips whose crop leaves ≥60 % of the frame) were set
                   # for corpora that are not this one. They ride in the panel
                   # hints, which is where a reference belongs.
                   'bars_max': None,
                   'text_coverage_max': None,
                   'safe_area_min': None,
                   # 🤖 The may-be-AI-generated flag, and the ONE cut in this
                   # section whose polarity is inverted: a LOW
                   # `motion_irregularity` is the suspicious one, because real
                   # footage moves erratically and generated footage is smoother
                   # than the world. Hence a _floor, and raising it flags more.
                   #
                   # Empty, and here the reason is stronger than "it is your
                   # footage". There IS no published cut to ship: the method's
                   # own paper reports only AUC and average precision, which are
                   # rank metrics that need no absolute scale, and its reference
                   # implementation contains no threshold anywhere. The number's
                   # magnitude also moves with the encoder and with the frame
                   # count, so nobody's value transfers to anybody. Preview it
                   # against your own bank; there is no other way to set it.
                   'motion_irregularity_floor': None,
                   # 🩻 The defect sweep's three cuts, empty for a reason that is
                   # NOT quite the one above. Duplicated frames and blocking are
                   # damage rather than taste, so a default would be defensible
                   # in principle — but `block_score` and `blur_score` are raw
                   # filter outputs whose absolute value depends heavily on
                   # CONTENT: measured across four scenes at one fixed quality,
                   # `lavfi.block` spanned three orders of magnitude, while the
                   # same scene across a quality ladder moved by under 4×. So
                   # the signal is in the SPREAD within one bank, not in the
                   # number, and any default would be this app's test material
                   # deciding what counts as damaged in somebody else's. The
                   # dry run is how a cut gets chosen; the panel hints carry the
                   # orders of magnitude that make a first guess possible.
                   'dup_frames_max': None,
                   'block_max': None,
                   'blur_max': None,
                   # 🎥 The camera pass's only cut: flag shots whose camera
                   # wobbles more than you want. Empty, and here for a reason
                   # none of the above have — the number IS comparable between
                   # banks (it is a percentage of the frame width, so it does
                   # not move with resolution, content or encoder), but WHICH
                   # SIDE of it you want is the whole question. Someone training
                   # a locked-off product shot wants every wobble gone; someone
                   # training a handheld look wants exactly those clips and
                   # would set this cut to find them and keep them. A default
                   # would pick a side, and this app does not have one.
                   #
                   # For scale: a shot with no wobble at all measures under
                   # 0.10, and strong handheld tremor measures about 1.16.
                   'camera_shake_max': None,
                   # 🔗 Does one shot hold ONE scene: flag shots whose first and
                   # last embedded frames have drifted far enough apart that the
                   # shot probably holds a cut the detector missed. Empty, and
                   # for a reason that is neither "it is your footage" nor "there
                   # is no published number" — it is that the measured accuracy
                   # does not earn a default. Duration-matched, over 362 forged
                   # missed cuts against 337 real shots of this app's own
                   # encoder: AUC 0.719, and a cut at 0.80 catches 34 % of the
                   # missed cuts while flagging 14.6 % of honest shots. That is
                   # worth SORTING a bank by and not worth deciding anything on,
                   # so the number rides in the panel hint and the user chooses
                   # whether to switch it on at all.
                   #
                   # Panda-70M's own 1.0 does NOT convert into a default here:
                   # it is a Euclidean distance over ImageBind features, which
                   # is cosine 0.5 on unit vectors, and 0.5 sits below the first
                   # percentile of even completely unrelated CLIP ViT-L/14 frame
                   # pairs (measured: p1 0.501, median 0.720). It would flag
                   # nothing, ever. See video_temporal_coherence.
                   'coherence_floor': None,
                   'duplicate_threshold': 0.96},
    # consistency_strength: the dx8152 LoRA anchors STRUCTURE (composition/
    # background), not the face — its own guide says start at 0.5 and that
    # 0.8-1.0 "can prevent edits from applying". 0.9 made every variation a
    # near-copy of the reference. 0 disables the LoRA entirely.
    'klein': {'consistency_lora': 'klein/Flux2-Klein-9B-consistency-V2.safetensors',
              # Optional user-pinned model files for the three required Klein
              # slots. Each accepts a ComfyUI-relative loader name (e.g.
              # 'klein/flux-2-klein-9b-fp8.safetensors' under models/unet or
              # models/diffusion_models; a bare name for a file at a root) OR an
              # ABSOLUTE path — a path under any registered model root (including
              # extra_model_paths.yaml roots) is converted to the relative name a
              # loader node needs. klein.consistency_lora and the
              # generation_lora_presets rows take a path the same way.
              # Empty = auto-detect (canonical download name, then the narrow
              # token scan) — the historical behaviour, byte for byte.
              #
              # The scan is deliberately narrow (wrong model >> missing model),
              # which means it DECLINES anything it cannot name: a UNET outside a
              # 'klein'-named folder, an encoder whose filename carries no known
              # token. Those files are on disk and get reported as MISSING, and
              # no amount of re-downloading fixes that. A pin removes the
              # resolver's discretion — the named file resolves, so the integrity
              # verdict (klein_invalid_assets) finally gets to say "present but
              # unreadable" when that is the truth.
              #
              # A pinned file that cannot be resolved falls back to auto-detection
              # with a visible badge in Settings — it never blocks generation. A
              # file genuinely outside every ComfyUI root cannot be loaded by
              # ComfyUI at all: register its folder in extra_model_paths.yaml (the
              # app parses it identically) — the badge says exactly that.
              'unet': '', 'text_encoder': '', 'vae': '',
              'consistency_strength': 0.5,
              # Optional generation-LoRA PRESETS (Idea by @waltm — Discord
              # feature request): named combinations the user picks per run.
              # Each preset: {name, loras: [{file, strength}]} — loras is an
              # ORDERED list (list order = chain order after the consistency
              # LoRA on the local Klein edit graph), file is a loras-relative
              # name (like consistency_lora; the app never hardcodes one).
              # There is deliberately NO automatic per-LoRA gating: the chosen
              # preset carries the intent (make an "NSFW full" preset if you
              # want one). Caps: 8 LoRAs/preset, 12 presets
              # (klein_edit_helper.MAX_GENERATION_LORAS / _PRESETS). The older
              # generation_loras flat list and the very old ultra_real_lora /
              # nsfw_lora keys are migrated in by _migrate_klein_loras() and
              # then dropped.
              'generation_lora_presets': [],
              # Which of the presets above the run panel STARTS on. Empty = none,
              # which is byte-for-byte the behaviour every install had before this
              # key existed (the picker opened on "None" on every single visit —
              # so a carefully configured preset applied only if you remembered to
              # re-pick it, and the PNG metadata of a run that forgot showed no
              # LoRA at all). It is a STARTING POINT, not a lock: the picker still
              # offers None and every other preset for that run, and choosing
              # differently there never rewrites this setting.
              # Fail-closed like the rest of the preset chain: a name matching no
              # configured preset falls back to "none", never to a blocked run.
              # Per ENGINE on purpose — klein.generation_lora_presets and
              # krea.generation_lora_presets are independent lists and the same
              # name can mean two different chains.
              'default_generation_lora_preset': '',
              # Optional instruction for small scraped-image rescue only.
              # Empty is intentional: never invent a restoration prompt for the user.
              'small_image_prompt': '',
              # Sampler steps for Klein GENERATION (variations, regenerate, small-image
              # rescue). 5 = the value hardcoded in the shipped workflow (node 77), so an
              # untouched install renders exactly as before. More steps = slower, usually
              # a cleaner render; clamped to 50 (face_dataset_service._IMPROVE_MAX_STEPS).
              # Raised on request by ashish.sinha (Discord). Separate from improve_steps,
              # which drives the manual "Upscale & improve" pass only.
              'generation_steps': 5,
              # Enhancement LoRA strength for every Klein EDIT/generation lane
              # (reference edit, variations, regenerate, small-image rescue) —
              # node 139 of improve skin.json, klein/realistic.safetensors.
              # The workflow pins that node at 0.8 and NO lane except "Upscale &
              # improve" ever overrode it, which did not matter while the file
              # shipped with nobody: the node was bypassed on every install. Once
              # Setup started downloading it (klein_enhancement_lora), a detail/
              # style LoRA at 0.8 quietly joined every edit and pulled results
              # away from the instruction — the "edits are not conformant" report.
              # 0.0 = the behaviour every install had before the LoRA existed
              # locally. Raise it to let the LoRA add detail on purpose.
              # Mirror of improve_base_lora_strength, which already defaults to 0.
              'edit_base_lora_strength': 0.0,
              # Manual "Upscale & improve" quality profile. Its INSTRUCTION was
              # already editable (identity_prompts.klein_improve) but the knobs
              # deciding how much the pass actually changes were hardcoded at the
              # call site — including BOTH LoRA strengths pinned to 0, which meant
              # the workflow's own realistic LoRA (0.8 in improve skin.json) never
              # applied at all. These defaults reproduce that exact historical
              # behaviour, so an untouched install renders byte-identically; raise
              # improve_base_lora_strength to actually let that LoRA work.
              'improve_steps': 4,
              'improve_base_lora_strength': 0.0,
              # Overrides klein.consistency_strength for THIS pass only. It is the
              # dx8152 consistency LoRA (anchors composition/background), NOT an
              # identity LoRA — clamped [0, 1.5] by enqueue_klein_edit.
              # 1.0 where generation defaults to 0.5: dx8152 warns that 0.8-1.0 "can
              # prevent edits from applying", which is a problem for a restaging and
              # exactly the point here — an improve pass must add detail WITHOUT
              # redrawing the composition. Tuned on real runs, not from the guide.
              'improve_consistency_strength': 1.0,
              # Total pixel budget the source is rescaled to before sampling, so it
              # is the output resolution. 2 = the value hardcoded in the workflow.
              'improve_megapixels': 2.0,
              # Which generation_lora_presets entry the ✨ Upscale & improve pass
              # chains after the consistency LoRA — by NAME, resolved fail-closed
              # at enqueue time like every other step of the preset chain (a
              # renamed or deleted preset degrades to "no extra LoRAs", never to
              # a blocked pass). '' = none, the behaviour every install had
              # before this key existed. GLOBAL like the improve instruction
              # (identity_prompts.klein_improve) and for the same reason: one
              # answer to "what will improve run with", editable from the
              # lightbox and from Settings, honoured by the single pass, the
              # 🔄 re-run and the batch alike. Klein only — SeedVR2 is a
              # restoration and chains nothing.
              'improve_lora_preset': ''},
    # Dataset variations — what BOTH local engines share, rather than what each
    # one does on its own. Its own namespace on purpose: a key under `klein` or
    # `krea` would be a value one engine owns and the other happens to read, and
    # the whole point of this one is that a dataset's shots come out the same
    # size whichever local engine rendered them.
    'variations': {
        # Total pixels every generated variation is rendered at, in megapixels,
        # on the CARD's ratio. 2.0 is Klein's historical hardcoded value, so an
        # untouched install frames exactly as before; Krea used to cap this at
        # the reference's own pixel count, which is what made its tiles smaller
        # than Klein's in the same dataset. Clamped [0.5, 2.0] — 2.0 is where
        # the edit models start to drift (output_geometry.MAX_OUTPUT_MP).
        'output_megapixels': 2.0,
    },
    # Krea hi-res fix — the optional SECOND latent pass on the Krea GENERATION
    # graph (workflows/krea2_turbo.json: the Test Studio grid and the LoRA Canvas).
    # Its own namespace for the same reason `variations` has one: the `krea`
    # block below is the Krea 2 Identity EDIT engine, a hand-built graph that
    # never loads this file, so a key there would read as a dial of the wrong
    # engine — and be silently ignored by it.
    #
    # WHAT IT BUYS: Krea composes at the resolution it samples. One pass asked
    # for the final size loses framing and starts duplicating subjects; one pass
    # kept small caps the detail no upscaler can invent afterwards. Sampling
    # small then re-sampling an upscaled latent lets the model DRAW that detail.
    'krea_hires': {
        # Latent upscale between the two passes. 1.0 = OFF, and OFF adds no node
        # to the graph at all — an install that leaves this alone renders exactly
        # what it rendered before the setting existed. 1.5 is the value measured
        # on the reference workflow this was ported from; the ceiling is 2.0
        # (utils/comfyui.KREA_HIRES_MAX_SCALE) because x2 on a latent is x4 the
        # pixels, and the second pass pays that in both VRAM and time.
        'scale': 1.0,
        # How much of the first pass the second one is allowed to rewrite. THE
        # dial of the feature: at 1.0 pass 2 ignores pass 1 and renders a
        # different picture at the larger size, defeating the point; too low and
        # it costs a full second pass to change nothing. 0.5 keeps the
        # composition and rewrites the texture.
        'denoise': 0.5,
        # Sampler steps for pass 2. 0 = inherit pass 1's count, which is the
        # right default: a refinement pass at denoise 0.5 only walks half the
        # schedule anyway. Set it to spend fewer (or more) than the first pass.
        'steps': 0,
    },
    # Krea 2 Identity Edit — the second LOCAL generation engine (services/
    # krea_edit_helper.py). Every value here is a RESOLUTION HINT or a sampler
    # knob, never a hardcoded machine path: blank/absent means "find it yourself"
    # (canonical filename first, then a narrow token match, across every
    # extra_model_paths root), which is what makes the engine work on installs
    # that look nothing like the developer's.
    'krea': {
        # Internal marker for the calibrated dataset-restaging defaults below.
        # It is intentionally not a user-facing setting.
        'calibration_version': KREA_CALIBRATION_VERSION,
        # Blank = auto-resolve a Krea 2 base under any 'krea'-named model folder,
        # preferring a Turbo then a Raw build. Set it to a filename to pin one.
        'base_model': '',
        # The edit LoRA the whole engine hangs on: Identity Edit V2, which needs
        # the comfyui-krea2edit 2.0.0 nodes. Not found under this name -> the
        # resolver scans the loras roots for a V2-or-newer krea2_identity_edit*
        # file, so a renamed download still works. A v1 file is used only when
        # named here.
        'identity_lora': 'krea/krea2_identity_edit_v2.safetensors',
        # Optional always-on generation LoRAs, as NAMED presets (mirrors
        # klein.generation_lora_presets — the mechanism is @waltm's idea). Pure
        # user data: [{name, loras: [{file, strength}]}], empty by default, and
        # the ONLY source of truth for which files may chain and in what order.
        # Krea never had the legacy single-slot LoRA keys Klein carries, so there
        # is no migration and no save carve-out — _deep_merge preserves a list
        # the incoming partial doesn't mention.
        'generation_lora_presets': [],
        # Krea's own starting preset for the run panel — the twin of
        # klein.default_generation_lora_preset, and deliberately a SEPARATE key:
        # the two preset lists are independent, so one name can name two
        # different chains. Empty = none = the historical behaviour.
        'default_generation_lora_preset': '',
        # THE consistency <-> prompt-adherence dial, in pixels: the resolution the
        # reference is shown to the vision text-encoder at. LOW = follows the
        # PROMPT (more variety, weaker likeness); HIGH = RESEMBLES the reference
        # (stronger likeness, but it starts copying the pose and the outfit you
        # asked it to change). 1024 is the v4 profile: identity first. It pairs
        # with ref_boost 4.0 — these two are ALWAYS shipped together, and the
        # 512/0.25 of v3 matched neither calibrated pair.
        'grounding_px': 1024,
        # 12 = the value the v4 benchmark actually ran at (v3 shipped 8, the
        # pack reference workflow's own). cfg is pinned at 1.0 in code
        # (guidance-distilled model) and is deliberately NOT a setting.
        'steps': 12,
        'identity_lora_strength': 1.0,
        # How hard the source latent is pushed back into the model each step.
        # 4.0 = the fidelity value the engine's own v1.2 notes give for strong
        # face likeness, and the measured winner. See _migrate_krea_calibration
        # for what that measurement does and does not establish.
        'ref_boost': 4.0,
    },
    # The ✨ Upscale & improve pass — which engine runs it. Its own namespace
    # rather than a key under `klein`, because the whole point of the setting is
    # that the pass is no longer Klein-only: 'klein' rewrites detail, 'seedvr2'
    # restores it without reinterpreting. 'klein' is the default because it is
    # what every improve did before this setting existed.
    'improve': {
        'engine': 'klein',
        # --- The finishing pass -------------------------------------------
        # Three pixel operations run by the APP on the result of ✨ Upscale &
        # improve (utils/photo_finish.py), not by ComfyUI. The reference
        # workflow they are ported from does them with three third-party packs;
        # shipping that dependency would break the rule the installer is built
        # on — it downloads models, never node packs, and the graphs this app
        # builds must run on a bare ComfyUI. None of the three needs a model or
        # a GPU, so they belong on this side of the wire.
        #
        # All three ship at 0 = off: an install that leaves them alone keeps the
        # exact bytes ComfyUI wrote, and the pass does not even re-encode.
        #
        # How much of the source's grade to put back after the pass. An edit at
        # denoise 1.0 keeps the content and loses the colours — skin warms or
        # cools and a dataset ends up holding two colour worlds depending on
        # which images went through. 0.8 is the reference value; 1.0 forbids the
        # pass any colour change at all, which is usually too strict.
        # KLEIN ONLY, deliberately: SeedVR2 already grades back onto its source
        # inside the node (seedvr2.color_correction), and doing it twice is two
        # transforms fighting over the same statistics.
        'colour_match': 0.0,
        # Unsharp amount. 0.55 is the reference value. This is local contrast at
        # a 1 px radius — the finest octave, the one diffusion leaves empty —
        # not a global "sharpness" slider.
        'sharpen': 0.0,
        # Film-grain standard deviation, in [0, 1] units: 0.01 (the reference
        # value) is about +-2.5 levels of an 8-bit image. It reads as texture,
        # never as noise, and it is what stops a render looking plastic — the
        # eye reads a refilled top octave as "photograph". Values that look
        # sensible by analogy with other sliders (0.1, 0.3) are heavy noise.
        'grain': 0.0,
        # How much of that grain is coloured. 0 = luminance-only (film-like),
        # 1 = independent per channel (reads as sensor noise). 0.2 is the
        # reference value.
        'grain_saturation': 0.2,
    },
    # 📷 Camera angles — the lane that moves the CAMERA rather than the subject
    # (services/camera_angles.py explains why that needs its own base model).
    # Same discipline as every other engine block: blank means "find it
    # yourself", never a machine path. A pin exists for the install whose files
    # the resolver cannot recognise — three different Qwen text encoders share
    # `models/text_encoders`, and a renamed one is on disk but invisible.
    # A pin that cannot be resolved falls back to auto-detection; it never
    # blocks a render.
    'camera': {
        'unet': '', 'text_encoder': '', 'vae': '',
        # The Multiple-Angles LoRA. Pinning something else here does not make
        # the lane "wrong" — it makes it a different lane, and that is the
        # user's business, exactly like a pinned Klein base.
        'angles_lora': '',
        # The 4-step Lightning LoRA. Blank and absent = the graph raises its own
        # step count instead (qwen_camera_helper.STEPS_WITHOUT_SPEED_LORA);
        # speed is the only thing this file buys.
        'speed_lora': '',
    },
    # SeedVR2 — the FIDELITY upscaler (services/seedvr2_helper.py, issue #32 by
    # SurpassHR). Not a generation engine: it restores detail and leaves the
    # content alone, which is the opposite trade from Klein's ✨ improve. Same
    # discipline as every other engine block: blank means "find it yourself",
    # never a machine path.
    'seedvr2': {
        # Blank = auto-resolve: the canonical 3B FP8 build when present, else the
        # first build in the SEEDVR2 folder. Set it to a filename to pin one (a
        # 7B build you dropped in yourself resolves exactly the same way).
        'model': '',
        # Same contract for the VAE: blank = the canonical ema_vae_fp16, else the
        # first file in the folder whose name says VAE. Set it to a filename when
        # yours is named something the heuristic cannot recognise — a pin is
        # honoured against the whole folder, which is the only reason it exists.
        'vae': '',
        # Target for the SHORT edge in pixels; the long edge follows the source
        # aspect. 1080 is the node's own default and a sane dataset target — LoRA
        # training buckets rarely exceed it, so going higher mostly costs VRAM.
        'resolution': 1080,
        # Hard cap on the LONG edge, 0 = none. The VRAM safety valve on a wide
        # panorama, where a 1080 short edge can mean 4000+ px across.
        'max_resolution': 0,
        # How the result is graded back onto the source's colours. 'lab' is the
        # node's default and the most conservative; 'wavelet' preserves broad
        # tone better on heavily degraded sources. Colour fidelity is the whole
        # reason this engine exists, so this is deliberately exposed.
        'color_correction': 'lab',
        # How the high-resolution (tiled) lane is chosen, when the TTP node pack
        # is installed. 'auto' (default) tiles when tiling helps — past the size
        # the model is comfortable at, or when the frame would not fit. Tiling
        # preserves high-frequency detail, not just VRAM (SurpassHR's
        # side-by-side, GitHub #32); the old VRAM-only rule meant the bigger
        # your card the less often you got the better picture, and it is gone.
        # 'always' tiles whenever there is more than one tile to make; 'never'
        # stays full-frame. Without the pack this has no effect.
        'tiling': 'auto',
        # Side of one tile, in pixels — THE VRAM lever of this engine. 1024 is
        # the contributed value and a good one on a big card; on 8 GB, 768 or
        # 512 is the difference between a 4K upscale and an out-of-memory, at
        # the cost of more seams. It also sizes the VAE's tiled encode/decode,
        # so it helps on the full-frame lane too, tiling pack or not.
        'tile_px': 1024,
        # Output short edge past which 'auto' tiles. 0 (default) = derive it from
        # the tile size (1.5x = the shipped 1536 at a 1024 tile) so the crossover
        # follows the tile. A positive value places it by hand.
        'tile_threshold': 0,
        # Transformer blocks offloaded to system RAM during inference. 0 = none
        # (fastest). Raise it to fit a bigger build on a smaller card; it trades
        # speed for VRAM headroom, it does not change the result.
        'blocks_to_swap': 0,
    },
    # Z-Image pipeline — the two loader refs the shipped Test Studio workflow used
    # to hardcode from the developer's own ComfyUI (reported by bobba84, GitHub #18).
    # BLANK = "find it yourself": services/zimage_model_resolver scans every
    # registered vae / text_encoders root, sub-folders included, case- and
    # separator-insensitively (z_ae, z ae, z-ae, ae.safetensors; qwen_3_4b in any
    # sub-folder). Set either to a filename to PIN it — a pinned value is used as-is
    # and is never second-guessed, which is also the escape hatch when a shared
    # ComfyUI carries several plausible files (a FLUX.1 `ae.safetensors`, say).
    'zimage': {'vae': '', 'text_encoder': ''},
    # Editable identity / quality prompts (feature request by @bbsorry / 雨田壹).
    # The identity "locks" that ride ahead of every generated variation used to be
    # hardcoded and invisible; these overrides expose them without touching the
    # reproducibility invariant. EACH string default is '' on purpose: blank means
    # "use the shipped default", so the no-override path stays byte-identical to
    # the historical hardcoded prompt (get_identity_prompt falls back to the
    # constant). A non-blank value wins. Keys:
    #   face_single  — API-engine identity guard, single reference (IDENTITY_GUARD)
    #   face_multi   — API-engine identity guard, multi reference (IDENTITY_GUARD_MULTI)
    #   klein_identity — Klein restage + face-identity block (wrap_variation_klein)
    #   klein_improve  — the fixed "Klein upscale & improve" instruction
    # klein_improve_enabled (default True): when False the manual "Klein upscale &
    # improve" applies NO prompt at all (pure upscale), instead of the default/override.
    # The four flat keys above are the HUMAN overrides and keep their historical
    # names/meaning (never renamed — they are in user config files since the feature
    # shipped). `by_subject` holds the non-human ones,
    # {animal|creature|object|other: {face_single|face_multi|klein_identity: text}},
    # each read with NO fallback to the flat key: an override written on an Animal
    # dataset must never ride on a human generation (reported by ashish.sinha).
    # Empty by default — a subject with no entry follows its shipped default.
    # The five OTHER prompt parts, hardcoded until this wave and shipped in every
    # local-edit prompt: markings_lock (the skin hold order), outfit_vary /
    # expression_neutral (the two directives baked into every human shot),
    # outfit_palette (the concrete garments, one per LINE), render_tail_sfw /
    # render_tail_nsfw (the photographic tail) and framing_face|bust|body|back
    # (the per-framing detail block). Same contract as the four above — '' means
    # the shipped default — and the same split: the tail and the framing blocks
    # are per subject (anime's tail asks for an illustration, not a photograph) so
    # they live under `by_subject` for non-human types; the rest are flat.
    'identity_prompts': {'face_single': '', 'face_multi': '', 'klein_identity': '',
                         'klein_improve': '', 'klein_improve_enabled': True,
                         'markings_lock': '', 'outfit_vary': '', 'expression_neutral': '',
                         'outfit_palette': '', 'render_tail_sfw': '', 'render_tail_nsfw': '',
                         'framing_face': '', 'framing_bust': '', 'framing_body': '',
                         'framing_back': '',
                         'by_subject': {}},
    # User shot catalogs imported from JSON, {subject_type: [{id,label,prompt,
    # framing,nsfw?}]} — idea by ashish.sinha (Discord): have an LLM write 40 shots
    # instead of typing them. Stored SERVER-side rather than in localStorage so a
    # catalog survives a browser wipe, shows up on the phone as well as the desktop
    # and rides along in the full backup. Written by the workspace's Import button
    # (validated client-side by shotImport.js) and re-checked on read by
    # face_variations.sanitize_custom_shots — this file is hand-editable, and a
    # label shadowing a built-in one would hijack prompt/aspect/NSFW resolution.
    'custom_shots': {},
    'updates': {'repo': 'perfectgf/lora-dataset-studio'},      # GitHub repo for the release feed
    # ◉ LoRA Canvas: 🔌 external LoRA plugin nodes pinned on the board.
    # Each: {filename (loras-relative), strength [0..2], x, y (board coords)}.
    # Cap 16, deduped by filename — sanitized in the PUT route.
    'canvas': {'external_loras': []},
    # 📤 Publish to Civitai. The API is always civitai.com; `link_host` is the
    # domain the app OPENS links on (civitai.red is the same site and account
    # behind a second domain, and the session cookie is per domain — a user
    # signed in on the mirror lands on a 404 for their own draft otherwise).
    # The key itself is CIVITAI_API_KEY, shared with the scraper and the 🌐
    # prompt browser.
    'civitai': {'link_host': 'civitai.com'},                  # 'civitai.com' | 'civitai.red'
}

_lock = threading.Lock()
_cache = None


def defaults() -> dict:
    """A deep COPY of the shipped defaults, for callers that must show the user
    what a setting would be if they never touched it.

    Exposed over the API (`config_defaults` in the settings payload) so the
    Settings UI can offer a per-field "Reset to default" without ever holding a
    second copy of these numbers. A literal typed into the frontend would go
    stale the next time a default moves here, and the reset button would then
    quietly restore a value that is no longer the default — a lie the user
    cannot see. Derived, never duplicated: this is the SAME dict the merge in
    load_config() uses.

    A copy, not the live object: a caller mutating the returned tree (jsonify
    does not, but a future one might) must not rewrite the app's defaults."""
    return copy.deepcopy(DEFAULTS)

def _deep_merge(base, override):
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def _number_is(value, expected):
    """Strict-enough numeric comparison for hand-editable JSON settings."""
    try:
        return float(value) == expected
    except (TypeError, ValueError):
        return False


def _migrate_krea_pose_profile(conf: dict, stored: dict, incoming: dict | None = None) -> dict:
    """Apply calibrated Krea pose defaults only to untouched old profiles.

    ``config.json`` overrides ``DEFAULTS``. The first Krea profile saved
    1024 / 4.0; calibration v2 then saved
    512 / 1.0 / 10.  Both are reference-dominated for diverse dataset poses. Only
    those exact shipped profiles are upgraded. Any other value is an intentional
    choice. An explicit save of a calibration knob is also intentional and gets
    the marker rather than being rewritten.
    """
    stored_krea = (stored or {}).get('krea')
    krea = conf.get('krea')
    if not isinstance(stored_krea, dict) or not isinstance(krea, dict):
        return conf
    try:
        stored_version = int(stored_krea.get('calibration_version', 0) or 0)
    except (TypeError, ValueError):
        stored_version = 0
    if stored_version >= KREA_CALIBRATION_VERSION:
        return conf

    incoming_krea = (incoming or {}).get('krea')
    explicit_calibration = isinstance(incoming_krea, dict) and any(
        key in incoming_krea for key in ('grounding_px', 'ref_boost', 'steps'))
    if explicit_calibration:
        krea['calibration_version'] = KREA_CALIBRATION_VERSION
        return conf

    is_v1_default = (
        stored_version < 2
        and _number_is(stored_krea.get('grounding_px'), _LEGACY_KREA_GROUNDING_PX)
        and _number_is(stored_krea.get('ref_boost'), _LEGACY_KREA_REF_BOOST)
        # Older config files did not record steps, so absence means their
        # shipped 10-step profile; a present non-10 value is a user choice.
        and _number_is(stored_krea.get('steps', _PREVIOUS_KREA_STEPS),
                       _PREVIOUS_KREA_STEPS))
    is_v2_default = (
        stored_version == 2
        and _number_is(stored_krea.get('grounding_px'), _PREVIOUS_KREA_GROUNDING_PX)
        and _number_is(stored_krea.get('ref_boost'), _PREVIOUS_KREA_REF_BOOST)
        and _number_is(stored_krea.get('steps', _PREVIOUS_KREA_STEPS),
                       _PREVIOUS_KREA_STEPS))
    # v3 shipped 512 / 0.25 / 8 and v4 goes back to the identity-first pair
    # 1024 / 4.0 / 12. What that rests on, stated plainly because it walks back a
    # default this project moved away from TWICE on purpose: a benchmark on ONE
    # reference, four scored images per profile, where 1024/4.0 led by +0.17 face
    # similarity on bust framing with no overlap between the runs — and did so at
    # a LOWER reference pull, so the extra likeness was not bought by recopying
    # the pose. The face-framing cards were dominated by seed noise (0.26 spread
    # between two images of the SAME profile) and measured nothing; body framings
    # produced no score at all. It is a deliberate product choice, not a proven
    # optimum. Whoever reconsiders it should widen the evidence to a second face
    # before trusting the number.
    is_v3_default = (
        stored_version == 3
        and _number_is(stored_krea.get('grounding_px'), _V3_KREA_GROUNDING_PX)
        and _number_is(stored_krea.get('ref_boost'), _V3_KREA_REF_BOOST)
        and _number_is(stored_krea.get('steps', _V3_KREA_STEPS), _V3_KREA_STEPS))
    if is_v1_default or is_v2_default or is_v3_default:
        krea['grounding_px'] = DEFAULTS['krea']['grounding_px']
        krea['ref_boost'] = DEFAULTS['krea']['ref_boost']
        krea['steps'] = DEFAULTS['krea']['steps']
        krea['calibration_version'] = KREA_CALIBRATION_VERSION
    return conf

# --- engines added by an update --------------------------------------------
# _deep_merge REPLACES lists (it only recurses into dicts), which is right for
# every other list we store — but engines.enabled doubles as "which engines
# exist", so a config saved before an engine shipped pinned its owner to the old
# catalogue forever: the more someone used the app, the fewer new engines they
# got, with no hint one existed. New SCALAR keys never had this problem, they
# fall back to their default; this is a list-only failure mode.
#
# The whole difficulty is telling "this engine didn't exist when I saved" from
# "I unchecked this on purpose" — blindly adding back what's missing would undo
# an explicit choice, which is worse than the bug. So a save records the
# catalogue the choice was made from (engines.known), and only engines absent
# from that ledger are merged in on read. Configs written before the ledger
# existed have no such record, but we know from the shipping history exactly
# which engines they could have been offered:
LEGACY_KNOWN_ENGINES = ('nanobanana', 'chatgpt', 'klein')
# ^ never extend this tuple. A new engine goes in DEFAULTS['engines']['enabled']
# and nowhere else; adding it here would mean "everyone has already seen it",
# i.e. exactly the bug this fixes.
#
# Only ONE key in DEFAULTS is a list of choices (engines.enabled) — the other
# list, klein.generation_lora_presets, is pure user data with an empty default
# and nothing to merge. Hence a named, tested helper rather than a framework;
# a second list-of-choices key should reuse the same known/enabled shape.


def _clean_engines(seq):
    return [e for e in (seq or []) if isinstance(e, str) and e]


def _engine_catalog(*groups):
    """Every engine this build knows about, in DEFAULTS order, plus any extra
    (older or hand-written) names the caller passes — nothing is ever dropped."""
    from .engines.registry import ids
    out = list(ids() or DEFAULTS['engines']['enabled'])
    for group in groups:
        for e in _clean_engines(group):
            if e not in out:
                out.append(e)
    return out


def _merge_new_engines(conf: dict, user: dict) -> dict:
    """Add engines that appeared since the user's saved selection (in place).

    Read-time only — the config file is never rewritten, so the fix applies to
    every existing install without a migration, and a downgrade still finds what
    it wrote. `user` is the raw file: an absent engines.enabled means the user
    never expressed a choice and already sits on the full default catalogue.

    Doubles as the shape guard for this section — config.json is hand-editable
    and a string where a list belongs would otherwise reach every consumer."""
    eng = conf.get('engines')
    if not isinstance(eng, dict):
        eng = conf['engines'] = copy.deepcopy(DEFAULTS['engines'])
    if not isinstance(eng.get('enabled'), list):
        eng['enabled'] = list(DEFAULTS['engines']['enabled'])
    saved = ((user or {}).get('engines') or {})
    saved = saved.get('enabled') if isinstance(saved, dict) else None
    if not isinstance(saved, list):
        eng['enabled'] = _engine_catalog()
        return conf
    enabled = _clean_engines(eng.get('enabled'))
    if not enabled:
        # An empty list reads as "no restriction" downstream (face_dataset_service);
        # filling it in would turn that into a real, restrictive selection.
        eng['enabled'] = enabled
        return conf
    known = ((user or {}).get('engines') or {}).get('known')
    known = _clean_engines(known) if isinstance(known, list) else []
    known = known or list(LEGACY_KNOWN_ENGINES)
    eng['enabled'] = enabled + [e for e in _engine_catalog()
                                if e not in known and e not in enabled]
    eng['known'] = _engine_catalog(known, eng['enabled'])
    return conf


def _stamp_known_engines(merged: dict, partial: dict) -> dict:
    """Record the catalogue a selection was made from, on the saves that carry
    one. Only then: a save of some unrelated section must not certify that its
    author ever saw the engines they don't have enabled."""
    incoming = (partial or {}).get('engines')
    eng = merged.get('engines')
    if not isinstance(incoming, dict) or 'enabled' not in incoming or not isinstance(eng, dict):
        return merged
    eng['known'] = _engine_catalog(eng.get('known'), eng.get('enabled'))
    return merged


MIGRATED_LORA_PRESET_NAME = 'My LoRAs'

def _migrate_klein_loras(conf: dict, convert: bool = True) -> dict:
    """Two-stage soft migration of the pre-preset generation-LoRA formats into
    klein.generation_lora_presets (in place):
      (a) the very old single-slot keys ultra_real_lora / nsfw_lora become rows
          of the intermediate flat list (keeping their configured strengths);
      (b) a non-empty flat `generation_loras` list becomes ONE named preset
          ('My LoRAs'); the per-row nsfw_only flag is dropped — presets carry
          the intent now.
    Every legacy key is then removed so it can't shadow the presets. Idempotent
    (the preset is only created once, by name) and applied on EVERY load — a
    config.json written by any older version keeps working — and on save,
    which purges the legacy keys from the file.
    `convert=False` drops the legacy keys WITHOUT converting them: used when a
    save explicitly carries `generation_lora_presets` (the client already
    speaks the preset format, so the presets are authoritative — otherwise
    deleting the migrated preset in Settings would resurrect it from the
    file's legacy keys)."""
    k = conf.get('klein')
    if not isinstance(k, dict):
        return conf
    # (a) single-slot keys -> intermediate flat rows
    lst = k.pop('generation_loras', None)
    lst = [dict(e) for e in lst if isinstance(e, dict)] if isinstance(lst, list) else []
    for file_key, strength_key in (('ultra_real_lora', 'ultra_real_strength'),
                                   ('nsfw_lora', 'nsfw_strength')):
        f = (k.pop(file_key, '') or '')
        f = f.strip() if isinstance(f, str) else ''
        s = k.pop(strength_key, None)
        if convert and f and not any(e.get('file') == f for e in lst):
            lst.append({'file': f,
                        'strength': float(s) if isinstance(s, (int, float)) else 0.6})
    # (b) flat rows -> one named preset (nsfw_only dropped on purpose)
    presets = k.get('generation_lora_presets')
    presets = [dict(p) for p in presets if isinstance(p, dict)] if isinstance(presets, list) else []
    if convert:
        rows = []
        for e in lst:
            f = e.get('file')
            f = f.strip() if isinstance(f, str) else ''
            if not f:
                continue
            s = e.get('strength')
            rows.append({'file': f,
                         'strength': float(s) if isinstance(s, (int, float)) else 0.6})
        if rows and not any(p.get('name') == MIGRATED_LORA_PRESET_NAME for p in presets):
            presets.append({'name': MIGRATED_LORA_PRESET_NAME, 'loras': rows})
    k['generation_lora_presets'] = presets
    return conf

def load_config(force=False) -> dict:
    global _cache
    with _lock:
        if _cache is not None and not force:
            return copy.deepcopy(_cache)
        user = {}
        p = _config_path()
        if p.exists():
            try:
                user = json.loads(p.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                user = {}
        if not isinstance(user, dict):
            user = {}
        _cache = _merge_new_engines(
            _migrate_klein_loras(
                _migrate_krea_pose_profile(_deep_merge(DEFAULTS, user), user)),
            user)
        return copy.deepcopy(_cache)

def save_config(partial: dict, *, plugin_id=None) -> dict:
    global _cache
    with _lock:
        p = _config_path()
        current = {}
        if p.exists():
            try:
                current = json.loads(p.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                current = {}
        # convert=False when this save explicitly carries the presets: the
        # client already speaks the preset format, so a legacy key left in the
        # file must not resurrect a preset the user just deleted — only purge.
        if not isinstance(current, dict):
            current = {}
        incoming_engines = (partial or {}).get('engines')
        if plugin_id and isinstance(incoming_engines, dict) and 'enabled' in incoming_engines:
            # A plugin edits only its own slice of this shared list. Merge under
            # the write lock so a stale settings page cannot undo other choices.
            owned = plugin_engine_ids(plugin_id)
            effective = _merge_new_engines(_deep_merge(DEFAULTS, current), current)
            partial = copy.deepcopy(partial)
            partial['engines']['enabled'] = [
                engine for engine in effective['engines']['enabled'] if engine not in owned
            ] + incoming_engines['enabled']
        merged = _stamp_known_engines(_migrate_klein_loras(
            _migrate_krea_pose_profile(_deep_merge(current, partial or {}), current,
                                       partial or {}),
            convert='generation_lora_presets' not in ((partial or {}).get('klein') or {})),
            partial)
        tmp = p.with_suffix('.json.tmp')
        tmp.write_text(json.dumps(merged, indent=2, ensure_ascii=False), encoding='utf-8')
        tmp.replace(p)
        _cache = None
    return load_config()

def get(dotted: str, default=None):
    node = load_config()
    for part in dotted.split('.'):
        if not isinstance(node, dict) or part not in node:
            return default
        node = node[part]
    if dotted in ('engines.enabled', 'engines.default'):
        from .engines.registry import available_specs
        available = tuple(spec.id for spec in available_specs())
        if dotted == 'engines.enabled':
            return [engine for engine in (node or []) if engine in available]
        return node if node in available else (available[0] if available else None)
    return node

def is_configured() -> bool:
    return _config_path().exists()

def secret(name: str):
    val = (os.environ.get(name) or '').strip()
    return val or None


# str.splitlines() recognizes more separators than CR/LF.  In particular, a
# vertical tab (and the Unicode line/paragraph separators) embedded in a value
# becomes a fresh NAME=value assignment the next time the file is rewritten.
# CR/LF remain valid delimiters *between* .env assignments; every other
# splitlines separator is rejected in an existing file before it can be
# normalized into a real newline.
_UNSAFE_ENV_FILE_SEPARATORS = frozenset(
    '\x00\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029'
)
_UNSAFE_SECRET_CATEGORIES = frozenset({'Cc', 'Cf', 'Zl', 'Zp'})


def _validated_secret_updates(d: dict) -> dict:
    updates = {}
    for name, value in (d or {}).items():
        if name not in SECRET_KEYS or not value:
            continue
        if (not isinstance(value, str)
                or any(unicodedata.category(ch) in _UNSAFE_SECRET_CATEGORIES
                       for ch in value)):
            raise ValueError(f"secret '{name}' must be a single line of text")
        updates[name] = value
    return updates


def _read_safe_env_lines() -> list[str]:
    if not ENV_PATH.exists():
        return []
    raw = ENV_PATH.read_text(encoding='utf-8')
    if any(ch in _UNSAFE_ENV_FILE_SEPARATORS for ch in raw):
        raise ValueError(
            'the existing .env contains an unsafe non-standard line separator'
        )
    return raw.splitlines()


def validate_secrets(d: dict) -> None:
    """Validate a prospective secret update without changing disk or process env.

    Routes call this before saving config.json so an invalid combined request is
    rejected atomically.  set_secrets repeats the checks as defence in depth for
    non-HTTP callers.
    """
    updates = _validated_secret_updates(d)
    if updates:
        _read_safe_env_lines()


def _quote_env_value(value: str) -> str:
    """Return a python-dotenv single-quoted value that round-trips exactly."""
    escaped = value.replace('\\', '\\\\').replace("'", "\\'")
    return f"'{escaped}'"


def set_secrets(d: dict) -> None:
    updates = _validated_secret_updates(d)
    if not updates:
        return
    lines = _read_safe_env_lines()
    for name, value in updates.items():
        lines = [l for l in lines if not l.startswith(f'{name}=')]
        lines.append(f'{name}={_quote_env_value(value)}')
    ENV_PATH.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    # Do not mutate the live process until persistence has succeeded.
    for name, value in updates.items():
        os.environ[name] = value
    load_dotenv(ENV_PATH, override=True)

def delete_secrets(names) -> None:
    """Remove saved secrets outright (clear a key). Separate from set_secrets,
    which SKIPS empty values on purpose so a blank field can't wipe a key by
    accident — deletion has to be an explicit action."""
    names = [n for n in (names or []) if n in SECRET_KEYS]
    if not names:
        return
    lines = _read_safe_env_lines()
    for name in names:
        lines = [l for l in lines if not l.startswith(f'{name}=')]
        os.environ.pop(name, None)   # load_dotenv won't unset a removed line, so drop it here
    ENV_PATH.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    load_dotenv(ENV_PATH, override=True)

_COMFY_DERIVED = {'output': ('output_dir', 'output'), 'input': ('input_dir', 'input'),
                  'models': ('models_dir', 'models'), 'loras': ('loras_dir', 'models/loras')}

# Stable display order for the four override fields (Settings, docs, API payload).
COMFY_DIR_KINDS = ('output', 'input', 'models', 'loras')


def resolve_comfyui_dir(kind: str, base_dir: str, explicit: str = ''):
    """Pure resolution of one ComfyUI folder: an explicit override wins, else it is
    derived from the install directory. Kept separate from `comfyui_dir` (which reads
    live config) so the Settings screen can PREVIEW the very same computation on
    unsaved field values — what the user is shown is then, by construction, what the
    app will use. Reported from Discord (vykas22): a ComfyUI launched with
    --input-directory/--output-directory looked like it was ignored, because the four
    override keys existed but had no field anywhere in the app.

    Whitespace-only is treated as empty: a stray space used to resolve to Path(' ')
    and silently shadow the derived folder."""
    _, sub = _COMFY_DERIVED[kind]
    explicit = (explicit or '').strip()
    if explicit:
        return Path(explicit)
    base = (base_dir or '').strip()
    return Path(base) / Path(sub) if base else None


def comfyui_dir(kind: str):
    key, _ = _COMFY_DERIVED[kind]
    return resolve_comfyui_dir(kind, get('comfyui.base_dir') or '',
                               get(f'comfyui.{key}') or '')

def aitoolkit_derived_python(root):
    """The interpreter an ai-toolkit checkout carries, ignoring any explicit
    `aitoolkit.python`. Both venv layouts exist: ai-toolkit's docs say `venv`,
    plenty of setups use `.venv`. Pick whichever actually exists; when neither
    does, return the historical default path so callers keep a concrete path to
    name in their "invalid" details (never None)."""
    root = Path(root)
    for env_dir in ('venv', '.venv'):
        p = (root / env_dir / 'Scripts' / 'python.exe' if os.name == 'nt'
             else root / env_dir / 'bin' / 'python')
        if p.exists():
            return p
    win = root / 'venv' / 'Scripts' / 'python.exe'
    return win if os.name == 'nt' else root / 'venv' / 'bin' / 'python'


def aitoolkit_path(kind: str):
    root = get('aitoolkit.dir') or ''
    if not root:
        return None
    root = Path(root)
    if kind == 'dir':
        return root
    if kind == 'datasets':
        return Path(get('aitoolkit.datasets_dir') or root / 'datasets')
    if kind == 'output':
        return Path(get('aitoolkit.output_dir') or root / 'output')
    if kind == 'hf_home':
        return Path(get('aitoolkit.hf_home') or root / 'hf-cache' / 'huggingface')
    if kind == 'venv_python':
        # An explicit interpreter wins — installs WITHOUT a venv folder exist
        # in the wild (conda, uv, system python; user-reported from Reddit).
        explicit = (get('aitoolkit.python') or '').strip()
        if explicit:
            return Path(explicit)
        return aitoolkit_derived_python(root)
    if kind == 'venv_python_derived':
        # What the app WOULD run without the explicit override. Only useful when
        # an explicit one is set and turns out to be broken: it is the working
        # interpreter we can then offer to switch to (GitHub #19, strouder —
        # a `aitoolkit.python` pointing at a torch-less Python silently beat a
        # perfectly good venv sitting right next to run.py).
        return aitoolkit_derived_python(root)
    if kind == 'jobs':
        return root / 'config' / 'generated'
    raise KeyError(kind)

def dataset_images_root() -> Path:
    p = get('paths.dataset_images_root') or ''
    root = Path(p) if p else _data_dir() / 'datasets'
    root.mkdir(parents=True, exist_ok=True)
    return root

def dataset_thumbs_root(create=False) -> Path:
    """Cached grid/board thumbnails of dataset images — pure derived data.

    Deliberately NOT inside dataset_images_root(): that tree is the user's
    dataset, it gets zipped on export, scanned on import and copied into a bank,
    and a `thumbs/` folder sitting in it would end up in every one of those.
    Under the app data dir it can be deleted wholesale at any time; the worst
    outcome is one re-encode.

    ``create=False`` for the READ path: a thumbnail request that finds nothing
    must not leave a directory behind (the /img/ route is read-only for the same
    reason), so the directory is created only when a file is about to be written.
    """
    root = _data_dir() / 'dataset_thumbs'
    if create:
        root.mkdir(parents=True, exist_ok=True)
    return root

def cloud_runs_root(create=True) -> Path:
    """Working area of cloud training runs (one ``run_<id>/`` per run: the
    exported dataset copy, the sample images and the mirrored training log).
    Relocatable — this is the directory that grows to tens of GB. It no longer
    holds the only copy of anything: checkpoints live in checkpoints_root()."""
    p = get('paths.cloud_runs_dir') or ''
    root = Path(p) if p else _data_dir() / 'cloud_runs'
    if create:
        root.mkdir(parents=True, exist_ok=True)
    return root

def checkpoints_root(create=True) -> Path:
    """The durable checkpoint store — one ``run_<id>/`` per cloud run holding the
    ``.safetensors`` it produced. Separate from cloud_runs_root() on purpose: the
    staging cleanup is allowed to throw its directory away, this one never is.

    ``create=False`` for the READ path: listing a run's saves happens on every
    hub poll, and an mkdir per run per poll buys nothing."""
    p = get('paths.checkpoints_dir') or ''
    root = Path(p) if p else _data_dir() / 'checkpoints'
    if create:
        root.mkdir(parents=True, exist_ok=True)
    return root

def backups_dir() -> Path:
    """Where 'Back up everything' writes its master archives (created on demand).
    Always under the app's data dir — never the (possibly relocated) datasets
    root — so a full backup never lands inside the very tree it is archiving."""
    d = _data_dir() / 'backups'
    d.mkdir(parents=True, exist_ok=True)
    return d

def bank_sources_root() -> Path:
    """Image folders CREATED by "Import to bank" — a copy of a dataset's kept
    images, so the new bank OWNS its files instead of pointing at the dataset's
    live folder (curating one would otherwise mutate the other). Deliberately
    NOT banks_root(): that one holds working data only and its contract is that
    it never contains source images."""
    root = _data_dir() / 'bank_sources'
    root.mkdir(parents=True, exist_ok=True)
    return root

def banks_root() -> Path:
    """Working data of the 🗃️ image banks (thumbnails + face-embedding cache),
    one subfolder per bank — never the source images, which stay in the user's
    folder untouched."""
    root = _data_dir() / 'banks'
    root.mkdir(parents=True, exist_ok=True)
    return root

def video_banks_root() -> Path:
    """Working data of the 🎬 video banks — THUMBNAILS AND NOTHING ELSE.

    The video bank stores bounds, not media: a clip is a pair of timestamps until
    the moment it is promoted. So unlike banks_root(), which also holds embedding
    caches, this tree only ever grows by one small .jpg per detected shot, and
    deleting it costs a thumbnail pass rather than a triage.

    Separate from banks_root() so the two lanes can be sized, moved and cleaned
    independently in Settings › Storage — a user with four hundred hours of rushes
    and a user with fifty thousand photos have very different problems."""
    root = _data_dir() / 'video_banks'
    root.mkdir(parents=True, exist_ok=True)
    return root

def video_bank_sources_root() -> Path:
    """Videos DOWNLOADED by 🕸 "Scrape the web into a bank" for the banks that
    scrape CREATES — one folder per bank, owned by the app.

    Deliberately NOT video_banks_root(): that tree's contract is thumbnails and
    nothing else, and a scraped .mp4 is real source media.

    Not every scraped clip lands here, and that is the point of the wording: a
    scrape sent to a bank you pointed at your own folder is added THERE, to the
    folder that bank follows. This root is what a scrape uses when it has no
    folder to follow yet — so it never has to invent a place inside yours.

    Same role as bank_sources_root() on the image side, kept apart for the same
    reason the two working roots are: hours of rushes and tens of thousands of
    photos are not the same storage problem."""
    root = _data_dir() / 'video_bank_sources'
    root.mkdir(parents=True, exist_ok=True)
    return root

def video_datasets_root() -> Path:
    """Built video training sets: one flat ``<dataset id>/`` per set, holding the
    encoded ``clip_0001.mp4`` files and their homonym ``.txt`` captions.

    Relocatable, and it is the video lane's equivalent of dataset_images_root() —
    this is the directory that grows to tens of GB, because unlike the bank it
    holds real encoded media. NEVER the same tree as dataset_images_root(): the
    image lane's storage layout is one folder per dataset id too, and sharing the
    root would make two different tables claim the same folder name."""
    p = get('paths.video_datasets_dir') or ''
    root = Path(p) if p else _data_dir() / 'video_datasets'
    root.mkdir(parents=True, exist_ok=True)
    return root

def secret_key() -> str:
    d = _data_dir(); d.mkdir(parents=True, exist_ok=True)
    f = d / 'secret_key'
    if not f.exists():
        f.write_text(_secrets.token_hex(32), encoding='utf-8')
    return f.read_text(encoding='utf-8').strip()


def register_plugin_defaults(plugin_id: str, mapping: dict) -> None:
    """A plugin's own settings defaults, merged under DEFAULTS['plugins'][<id>]
    at load. Keys a plugin owns inside a shared core section stay in the core
    DEFAULTS above (a stored key never moves)."""
    global _cache
    section = DEFAULTS.setdefault('plugins', {})
    section[plugin_id] = _deep_merge(section.get(plugin_id, {}), mapping)
    with _lock:
        _cache = None


def settings_ownership():
    """Combine historical ownership with discovered package declarations."""
    from .plugins.registry import active
    owners = copy.deepcopy(_PRODUCT_SETTINGS)
    registry = active()
    for pid, record in (registry.records.items() if registry else ()):
        manifest = record.manifest
        historical = owners.get(pid, {'sections': [], 'keys': {}, 'secrets': []})
        owners[pid] = {
            'sections': sorted(set(historical['sections']) | set(manifest.owned('config_sections'))),
            'keys': _deep_merge(historical['keys'], manifest.owns.get('config_keys_in_shared_sections', {})),
            'secrets': sorted(set(historical['secrets']) |
                              {p[8:] for p in manifest.permissions if p.startswith('secrets:')}),
        }
    return owners


def plugin_engine_ids(plugin_id):
    """Declared image engines whose selection a plugin settings page edits."""
    from .plugins.registry import active
    registry = active()
    record = registry.records.get(plugin_id) if registry and plugin_id else None
    return record.manifest.owned('engines') if record else ()


def settings_view(value, plugin_id=None):
    """Filter a settings payload without moving or deleting persisted keys."""
    owners = settings_ownership()
    sections = {section for spec in owners.values() for section in spec['sections']}
    keys = {(section, key) for spec in owners.values() for section, names in spec['keys'].items()
            for key in names}
    own = owners.get(plugin_id, {}) if plugin_id else {}
    result = {}
    for section, node in value.items():
        if section == 'plugins':
            if plugin_id and isinstance(node, dict) and plugin_id in node:
                result[section] = {plugin_id: copy.deepcopy(node[plugin_id])}
            continue  # Enablement is changed only through /api/plugins.
        if plugin_id:
            if section in own.get('sections', ()):
                result[section] = copy.deepcopy(node)
            elif section in own.get('keys', {}) and isinstance(node, dict):
                result[section] = {key: copy.deepcopy(item) for key, item in node.items()
                                   if key in own['keys'][section]}
        elif section not in sections:
            result[section] = ({key: copy.deepcopy(item) for key, item in node.items()
                                if (section, key) not in keys}
                               if isinstance(node, dict) else copy.deepcopy(node))
    if plugin_id:
        owned_engines = plugin_engine_ids(plugin_id)
        engines = value.get('engines')
        enabled = engines.get('enabled') if isinstance(engines, dict) else None
        if owned_engines and isinstance(enabled, list):
            result.setdefault('engines', {})['enabled'] = [
                engine for engine in enabled if isinstance(engine, str) and engine in owned_engines
            ]
    return result


def settings_secret_keys(plugin_id=None):
    owners = settings_ownership()
    if plugin_id:
        return tuple(k for k in owners.get(plugin_id, {}).get('secrets', ()) if k in SECRET_KEYS)
    owned = {key for spec in owners.values() for key in spec['secrets']}
    # Core model downloads and the prompt browser use these even with zero
    # products installed. Declared products share the same saved credential.
    shared_core = {'HF_TOKEN', 'CIVITAI_API_KEY'}
    return tuple(key for key in SECRET_KEYS if key not in owned or key in shared_core)


# Historical public settings retain their on-disk spelling. This ownership
# ledger also hides them when their package is absent from a Store install.
_PRODUCT_SETTINGS = {'api_engines': {'sections': [],
                 'keys': {'engines': ['chatgpt_auth',
                                      'chatgpt_subscription_model',
                                      'openrouter_model',
                                      'nanobanana_model',
                                      'chatgpt_image_model']},
                 'secrets': ['GEMINI_API_KEY', 'OPENAI_API_KEY', 'OPENROUTER_API_KEY']},
 'camera_angles': {'sections': ['camera'], 'keys': {}, 'secrets': []},
 'canvas': {'sections': ['canvas'], 'keys': {}, 'secrets': []},
 'civitai_publish': {'sections': ['civitai'], 'keys': {}, 'secrets': ['CIVITAI_API_KEY']},
 'cloud_training': {'sections': ['cloud'],
                    'keys': {'paths': ['cloud_runs_dir']},
                    'secrets': ['VAST_API_KEY', 'HF_CLOUD_TOKEN', 'HF_TOKEN']},
 'hf_publish': {'sections': [], 'keys': {}, 'secrets': ['HF_TOKEN']},
 'image_upscale': {'sections': [],
                   'keys': {'klein': ['improve_consistency_strength',
                                      'improve_character_lora_strength',
                                      'improve_steps',
                                      'improve_base_lora_strength',
                                      'improve_megapixels',
                                      'improve_lora_preset'],
                            'identity_prompts': ['klein_improve', 'klein_improve_enabled'],
                            'improve': ['colour_match', 'sharpen', 'grain', 'grain_saturation']},
                   'secrets': []},
 'live': {'sections': [], 'keys': {}, 'secrets': []},
 'model_tools': {'sections': ['quantize'], 'keys': {}, 'secrets': []},
 'resource_monitor': {'sections': [], 'keys': {}, 'secrets': []},
 'scrape': {'sections': [],
            'keys': {'klein': ['small_image_prompt']},
            'secrets': ['CIVITAI_API_KEY', 'PEXELS_API_KEY', 'REDDIT_CLIENT_ID']},
 'seedvr2': {'sections': ['seedvr2'], 'keys': {}, 'secrets': []},
 'video': {'sections': ['video_caption', 'video_bank', 'video', 'shot_detect'], 'keys': {}, 'secrets': ['VAST_API_KEY']}}
