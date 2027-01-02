import sys, pathlib
from urllib.parse import urlsplit

# The two local LLM daemons a developer machine may be running. The unit suite
# must reach neither, so that every machine agrees with CI (which runs neither).
_LOCAL_LLM_PORTS = frozenset({11434, 1234})
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import _basetemp_guard
from public_plugin_fixture import (
    bootstrap_public_packages, create_test_app, dispose_test_app,
    install_hf_gate_guard, isolated_plugin_runtime, marked_plugins,
)

bootstrap_public_packages()


def pytest_configure(config):
    """Refuse a --basetemp another live pytest run already owns.

    pytest rm_rf's the basetemp it is given (see _basetemp_guard), so two runs
    sharing one wipe each other's tmp_path trees mid-flight and fail on things
    that have nothing to do with the code. Several agents running this suite in
    parallel is now the norm, so the collision is refused here — with a message
    naming the other run — instead of surfacing as a phantom failure plus a
    handful of "ERROR at setup" half a suite later."""
    config.addinivalue_line('markers',
                           'plugins(*ids): load exactly these public products in the app fixture; '
                           'the closest marker replaces outer markers and plugins() keeps Store empty')
    basetemp = getattr(config.option, 'basetemp', None)
    if not basetemp:
        return                        # no --basetemp: pytest numbers per run, safe
    conflict = _basetemp_guard.claim(basetemp)
    if conflict:
        pytest.exit(conflict, returncode=pytest.ExitCode.USAGE_ERROR)
    # Ours is claimed - now collect what dead runs left next to it. A
    # killed pytest never releases: ~45 stale basetemps once held 105 GB
    # and made the training preflight refuse launches like a regression.
    _basetemp_guard.sweep_stale_siblings(basetemp)


def pytest_unconfigure(config):
    basetemp = getattr(config.option, 'basetemp', None)
    if basetemp:
        _basetemp_guard.release(basetemp)

@pytest.fixture(autouse=True)
def _restore_secret_env():
    """set_secrets() writes os.environ directly; snapshot & restore the secret keys.

    Also CLEAR them at setup: config.py runs load_dotenv(ENV_PATH) at import, and at
    collection time (before LDS_ENV is pointed at a tmp file) ENV_PATH is the real
    repo .env — so a developer who saved a real Gemini/OpenAI key via the app would
    leak it into os.environ and make "unconfigured" probes see a key. Starting each
    test with the keys unset makes the suite independent of the local .env; tests
    that need a key set it themselves via monkeypatch.setenv."""
    import os
    from app.config import SECRET_KEYS as keys   # stays in sync as keys are added
    saved = {k: os.environ.get(k) for k in keys}
    for k in keys:
        os.environ.pop(k, None)
    yield
    for k, v in saved.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v

@pytest.fixture(autouse=True)
def _no_live_comfyui_vram_release(monkeypatch):
    """Every GPU-exclusive vision window POSTs /free to ComfyUI — for real.

    `gpu_exclusive_vision_window` calls `free_comfyui_vram()`, which is a live
    `requests.post('<comfyui>/free', {"unload_models": true, "free_memory": true})`
    with a 10 s timeout. Nothing mocks it, so on a developer machine where
    ComfyUI is running the unit suite REALLY unloads that ComfyUI's models —
    measured 2026-07-28: eleven test files reach 127.0.0.1:8188, among them the
    whole bank-vision-concurrency file.

    Two costs, and the second is the one that gets misfiled. It has a side
    effect on a program nobody asked it to touch; and its duration is whatever
    that program happens to be doing — instant when ComfyUI is idle, seconds
    when it is mid-generation, the full 10 s timeout when the port answers but
    the server is wedged. A test asserting "Stop returns in under 5 s" then
    passes or fails on the state of an unrelated process. That is not a flake,
    it is an undeclared dependency.

    Tests that are ABOUT this call (test_vision_features) monkeypatch it
    themselves; a later setattr wins over this one, so they are unaffected."""
    from app.utils.comfyui import ComfyVramFreeVerdict
    monkeypatch.setattr('app.utils.comfyui.free_comfyui_vram',
                        lambda *a, **k: ComfyVramFreeVerdict.FREED)


@pytest.fixture(autouse=True)
def _no_live_comfyui_queue_interrupt(request, monkeypatch):
    """A cancel now asks ComfyUI to stop LDS's own running prompt
    (`interrupt_own_prompt`, 2026-09-06), and the memory button reads what
    ComfyUI runs (`running_prompt_identity`). Both go through one seam,
    `_running_entries` — a live GET /queue on 127.0.0.1:8188, followed by a
    POST /interrupt when the running prompt is exactly the caller's. On a
    developer machine the GET is a dependency on someone else's ComfyUI, the
    same undeclared dependency the fixture above names; the POST could never
    match a fixture id, but the suite must not be one typo away from stopping
    a real render. The seam answers "could not be asked", the path a machine
    without ComfyUI takes, so every caller keeps running its own logic.

    Tests that are ABOUT the two functions opt back in with
    @pytest.mark.comfyui_http and drive `requests` themselves; tests of the
    callers patch the functions, and a later setattr wins."""
    if request.node.get_closest_marker('comfyui_http'):
        return
    monkeypatch.setattr('app.utils.comfyui._running_entries', lambda *a, **k: None)


@pytest.fixture(autouse=True)
def _no_real_nvidia_smi_vram_reading(request, monkeypatch):
    """Every local training launch reads the card twice around its ComfyUI /free
    (`system_stats.gpu_vram_used_gb`, one fresh nvidia-smi fork each). Where the
    spawn is injected or real -- the video lane's `_spawn` seam, test_run_folder_log's
    dying_run -- nothing stubs subprocess, so 48 real nvidia-smi forks joined the
    suite (measured 61b009ae vs ad7557c3): a dependency on the box's driver, 5 s
    each on a hung one, exactly the undeclared dependency the fixture above names.

    None is the function's own "cannot answer" value, so the launch paths keep
    behaving. The test that is ABOUT the reading opts back in with
    @pytest.mark.gpu_reading and stubs `_gpu_sample` itself."""
    if request.node.get_closest_marker('gpu_reading'):
        return
    from app.services import system_stats
    monkeypatch.setattr(system_stats, 'gpu_vram_used_gb', lambda: None)


@pytest.fixture(autouse=True)
def _no_live_comfyui_input_visibility_probe(monkeypatch):
    """Staging a file now ASKS ComfyUI whether it can see it (GitHub #64).

    Same undeclared dependency as the fixture above, one door over: every
    `stage_input_image` / `stage_input_write` in the suite would HEAD
    `<comfyui>/view` — and `api_address()` always resolves, because config.py's
    DEFAULTS ship http://127.0.0.1:8188. On a machine running ComfyUI that call
    ANSWERS, with a 404 (the tmp_path a test staged into is obviously not that
    ComfyUI's input folder), and the guard would then refuse the staging. The
    suite would go red on the developer's machine and stay green in CI, which is
    the worst shape a test can take.

    None is the module's own "could not ask" verdict, so this stub puts every
    test back on the pre-#64 code path. Tests that are ABOUT the guard set their
    own value; a later setattr wins over this one.

    `_comfy_folder_note` is stubbed for the same reason and needs saying, because
    it is NOT on the same path: it only runs once the guard has already refused,
    so a test that sets the verdict to False would reach a live /system_stats
    through the message builder even with the line above in place."""
    monkeypatch.setattr('app.utils.comfy_fs.comfyui_sees_input', lambda *a, **k: None)
    monkeypatch.setattr('app.utils.comfy_fs._comfy_folder_note', lambda *a, **k: '')


@pytest.fixture(autouse=True)
def _no_live_comfyui_node_description_probe(request, monkeypatch):
    """A refused Studio run now ASKS ComfyUI why a node is missing
    (`node_description_fails`, GET `<comfyui>/object_info/<class>`), to tell a node it
    cannot describe from one it does not have. Same undeclared dependency as the
    fixtures above: on a machine running ComfyUI the question is answered by someone
    else's install, and the wording of a refusal would follow that machine's state.

    None is the function's own "could not ask", which keeps every refusal on the
    wording it had before the probe. Tests that are ABOUT the probe opt back in with
    @pytest.mark.comfyui_http and stub `requests` themselves; tests of the refusal
    set their own verdict, and a later setattr wins."""
    if request.node.get_closest_marker('comfyui_http'):
        return
    monkeypatch.setattr('app.utils.comfyui.node_description_fails', lambda *a, **k: None)


@pytest.fixture(autouse=True)
def _no_live_comfyui_node_info(request, monkeypatch):
    """Building an H3 graph with sparse attention now ASKS ComfyUI which
    H3-Optimizations release it runs (`fit_node_inputs`), and the Sage probe
    asks the block-attention switch. Same undeclared dependency as the fixtures
    above: `api_address()` always resolves to 127.0.0.1:8188, so on a machine
    running ComfyUI the graph would depend on whatever pack that ComfyUI has.

    None is `fetch_node_info`'s own "could not ask", which leaves every graph as
    the code writes it. Tests about the adaptation set their own value; tests
    marked @pytest.mark.comfyui_http drive `requests` themselves."""
    if request.node.get_closest_marker('comfyui_http'):
        return
    monkeypatch.setattr('app.utils.comfyui.fetch_node_info', lambda *a, **k: None)


@pytest.fixture(autouse=True)
def _reset_inmemory_registries():
    """dataset_activity is a process-global in-memory store (a batch dies with the
    process, not the request). With :memory: DBs each test restarts dataset ids at
    1, so a batch a PRIOR test began on 'dataset 1' would look live to the next
    test's fresh 'dataset 1' — enough to make the kind-switch guard 409 spuriously.
    Clear it around every test so in-memory activity never leaks across cases.

    The bank folder-sync cooldowns are process-global for the same reason: bank
    id 1 of a prior test would make the next test's first walk a no-op.

    The vision keep-warm LEASE is the same kind of global, and the nastiest: any
    test that crops/uploads through detect_head_bbox grants a 120 s lease, and
    every later test whose code path is "about to take the GPU" then calls
    revoke() -> a REAL HTTP POST to whatever answers on the Ollama URL. That is
    how test_training_queue_atomic failed once in a full suite and never alone:
    the launch under test paid for a live unload of a machine's actual Ollama,
    which can take tens of seconds. The suite must never depend on a lease left
    behind by an earlier test, nor talk to a live Ollama by accident.

    The 🔤 text-search query cache is a third one, and it bites the same way in
    reverse: it is keyed by PHRASE only (a CLIP vector depends on the checkpoint,
    not on the bank), so a query encoded by one test would be served from memory
    to the next — whose LDS_DATA_DIR is a different empty tmp dir. A test proving
    "the encoder is invoked exactly once" would then see zero calls and fail, and
    one proving "no ML python ⇒ 503" would silently get a cache hit and a 200.
    Both did, before this line existed."""
    from app.services import bank_jobs, bank_undo, clip_text_encoder
    from app.services import dataset_activity
    from app.services import image_bank_service, ollama_gpu_fence, vision_keepalive
    dataset_activity.reset()
    bank_jobs.reset()
    bank_undo.reset()
    image_bank_service.reset_folder_sync()
    image_bank_service.reset_score_memo()
    vision_keepalive.forget_lease()
    ollama_gpu_fence.reset_for_tests()
    clip_text_encoder.forget_memory_cache()
    yield
    dataset_activity.reset()
    bank_jobs.reset()
    bank_undo.reset()
    image_bank_service.reset_folder_sync()
    image_bank_service.reset_score_memo()
    vision_keepalive.forget_lease()
    ollama_gpu_fence.reset_for_tests()
    clip_text_encoder.forget_memory_cache()
    clip_text_encoder.release()

@pytest.fixture(autouse=True)
def _isolate_plugin_runtime():
    with isolated_plugin_runtime():
        yield


@pytest.fixture()
def plugin_app_factory(tmp_path, monkeypatch):
    """Real boot: factory(enabled=('video',), config_object={...})."""
    from copy import deepcopy
    from app import config

    applications = []
    defaults = deepcopy(config.DEFAULTS)

    def make(enabled=(), config_object=None):
        # Preserve the original app fixture's tmp_path/data layout on first boot.
        directory = tmp_path if not applications else tmp_path / f'app-{len(applications)}'
        config.DEFAULTS = deepcopy(defaults)
        application = create_test_app(directory, monkeypatch, enabled, config_object)
        applications.append(application)
        return application

    yield make
    for application in reversed(applications):
        dispose_test_app(application)


@pytest.fixture()
def app(request, plugin_app_factory):
    return plugin_app_factory(enabled=marked_plugins(request.node))

@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture(autouse=True)
def _no_patreon_service_call(tmp_path_factory, monkeypatch):
    """Keep the unit suite off the live Patreon service.

    `store/patreon.json` ships the real service (https://lds.perfectgf.fr), so a
    test that browsed the Store without its own Patreon configuration read the
    live members catalog: the v2026.10.18 release run failed once the service
    went online with two plugins (2026-10-18). A test that needs Patreon sets
    LDS_STORE_PATREON_CONFIG itself; one that checks the shipped file removes it."""
    monkeypatch.setenv('LDS_STORE_PATREON_CONFIG',
                       str(tmp_path_factory.getbasetemp() / 'no-patreon-config.json'))


@pytest.fixture(autouse=True)
def _no_hugging_face_gate_call(request, monkeypatch):
    """Keep the unit suite off the public internet.

    `cloud_training._assert_official_base_reachable` really opens
    https://huggingface.co/api/models/<repo>/tree/main, with an 8 s timeout, and
    **83 tests reached it** — measured, not estimated. Two costs, one of which
    has not been paid yet:

    * duration, and it is the answer to a mystery from 2026-07-28: two agents
      saw the suite take 620 s instead of 505 s and read that as the CAUSE of
      failing tests. It was this, a network dependency nobody declared;
    * a release trap. The call fails OPEN on timeouts and outages, but it RAISES
      on 401/403. The day HF gates a base, changes a quota, or a stale token is
      present, ~83 cloud tests fail at once and it will look exactly like a
      flake storm — the same shape as the ordering bug that failed a release
      that morning.

    A unit test must never depend on someone else's uptime. The tests that exist
    to exercise this gate opt back in with @pytest.mark.hf_gate, and they stub
    urlopen themselves, so the behaviour stays covered — only the traffic goes.
    """
    if request.node.get_closest_marker('hf_gate'):
        return
    from app.services import training_base_access
    monkeypatch.setattr(training_base_access, '_status', lambda url, token: None)
    install_hf_gate_guard(monkeypatch)


@pytest.fixture(autouse=True)
def _ollama_fence_never_reads_this_machine(request, monkeypatch):
    """Keep the unit suite off THIS machine's Ollama.

    The local-GPU fence probes `/api/ps` on the configured local endpoint before
    every Ollama call, and with no config that endpoint is 127.0.0.1:11434 — the
    developer's real Ollama. So the verdict of ~24 tests across test_captioning
    and test_dataset_service was decided by whatever happened to be resident
    there: empty runner, everything passes; anything loaded outside LDS (the
    image generator, another agent, a model the developer pulled a minute ago)
    and the fence correctly refuses, LocalOllamaFenceError propagates, and they
    all fail at once. Measured 2026-08-02: 0 failures with an empty runner, 24
    with `qwen3-vl:4b-instruct` loaded — same commit, same code, both times.

    That is not a flake, it is an undeclared dependency, and it is the worst
    kind: it makes CI red on a machine state nobody changed on purpose, and the
    failure looks like the fence is broken when the fence is doing its job.

    The claim file is stubbed for the same reason in the other direction: a test
    that admits a model would otherwise leave a claim on disk, and the next test
    to probe the same endpoint could re-adopt from it.

    Tests that are ABOUT the fence opt back in with @pytest.mark.ollama_fence
    and drive `requests` themselves, so the behaviour stays covered — only the
    dependency on someone else's GPU goes.
    """
    from app.services import ollama_gpu_fence as _fence
    if request.node.get_closest_marker('ollama_fence'):
        # Still isolate the process-global registries: ownership must never leak
        # from one test into the next, whoever drives the probe.
        _fence.reset_for_tests()
        yield
        _fence.reset_for_tests()
        return
    monkeypatch.setattr(_fence, '_probe', lambda endpoint: ('empty', set(), {}))
    monkeypatch.setattr(_fence, '_record_claim', lambda *a, **k: None)
    monkeypatch.setattr(_fence, '_read_claims', dict)
    _fence.reset_for_tests()
    yield
    _fence.reset_for_tests()


@pytest.fixture(autouse=True)
def _nothing_else_reads_this_machines_ollama(request, monkeypatch):
    """Keep the unit suite off THIS machine's local LLM daemons.

    The fence guard above closed one door in 2026-08-02 and left the building
    open. Measured 2026-08-29 with a socket tripwire on port 11434, full suite:
    **119 real connections, 59 tests, 24 files**. Two distinct leaks, and they
    do not cost the same thing:

    * `capabilities.probe_ollama` / `probe_ollama_model` — GET /api/tags, 118 of
      them, from every test that builds a capabilities payload (diagnostic,
      cloud routes, krea bases, seedvr2, setup_state, watermark…). A read: it
      lists installed models, loads nothing, reserves no VRAM. Cheap, but it
      still lets a daemon nobody declared decide a verdict.
    * `vision_ollama.describe_image_ollama` — **POST /api/generate**, reached by
      `detect_head_bbox` whenever a test uploads an image (test_dataset_routes,
      test_json_body_strict). That one is not a read: it LOADS the 8 GB vision
      model onto the shared GPU. Through LDS's own GPU fence that can stall a
      running Test Studio queue, and it competes with whatever else holds the
      card. A unit suite must never be able to do that.

    Forcing both to the "no daemon" answer is what CI already sees (no Ollama on
    the runner), so every machine agrees with CI instead of inventing a third
    behaviour. The stubs return exactly what the real failure path returns —
    False / [] / '' — so no caller learns a shape it would not see in the wild.

    `/api/tags` is the discriminator for the probe half on purpose: it is
    Ollama's path and nothing else's — ComfyUI probes `/history` through the
    same `_http_ok` and must keep working.

    LM Studio (port 1234) is covered by the same guard for the same reasons: a
    developer running it would otherwise have their suite load a model onto the
    shared card, and would get different verdicts from CI, which runs neither.

    Tests that are ABOUT any of this opt back in with @pytest.mark.ollama_http
    (or @pytest.mark.lmstudio_http) and drive `requests` themselves, so the
    behaviour stays covered.
    """
    if request.node.get_closest_marker('ollama_http'):
        return
    if request.node.get_closest_marker('lmstudio_http'):
        return
    import errno as _errno

    import requests as _requests

    # Cut the SOCKET, not the functions. The first version of this guard
    # stubbed `describe_image_ollama` & co. and turned 30 tests red — because
    # test_captioning (26 of them), test_vision_keepalive and test_studio_service
    # mock `vision_ollama.requests.post` and then exercise the REAL function to
    # assert its parsing, its retries and its lease bookkeeping. Replacing the
    # function stepped over their mock and tested nothing. Refusing the
    # connection underneath leaves every line of app logic running, on the exact
    # path a machine with no daemon takes; a test that installs its own
    # `requests` double still wins, because its setattr comes after this one.
    real_get, real_post = _requests.get, _requests.post

    def _refuse(url):
        # Shaped like the refusal a machine with no daemon actually produces —
        # a ConnectionRefusedError carrying ECONNREFUSED, wrapped by requests.
        # The shape is load-bearing, not decoration: ollama_gpu_fence walks the
        # exception chain (`_connection_refused`) to tell "nothing is listening"
        # from "something went wrong", and a bare ConnectionError would be filed
        # as `unknown` instead of `down`. A guard whose whole argument is "every
        # machine agrees with CI" must not invent a third answer of its own.
        # Same constructor as tests/test_ollama_gpu_fence.py::_refused.
        raise _requests.exceptions.ConnectionError(
            ConnectionRefusedError(
                _errno.ECONNREFUSED,
                f'the unit suite must not reach this machine\'s Ollama ({url}). '
                'A test that means to drive it takes @pytest.mark.ollama_http.'))

    def _is_local_llm_daemon(url):
        # Compare the PARSED port, never a substring. ':11434' happened to be
        # collision-free; ':1234' is not — it matches ':12345', a perfectly
        # ordinary fixture port, and would refuse those requests with a message
        # about a daemon the test never mentioned. The socket tripwire in
        # test_suite_is_hermetic_about_ollama.py already compares ports exactly;
        # this now agrees with it.
        try:
            return urlsplit(str(url)).port in _LOCAL_LLM_PORTS
        except ValueError:
            return False           # an unparseable port is not this machine's daemon

    def _get(url, *args, **kwargs):
        if _is_local_llm_daemon(url):
            _refuse(url)
        return real_get(url, *args, **kwargs)

    def _post(url, *args, **kwargs):
        if _is_local_llm_daemon(url):
            _refuse(url)
        return real_post(url, *args, **kwargs)

    # Port, not path: 11434 IS "the Ollama daemon on this machine" and 1234 is
    # "LM Studio's server", while a test that points either URL at a fixture
    # server of its own is not talking to them and must keep working. Everything
    # else on `requests` — ComfyUI, Hugging Face, the cloud provider — is
    # delegated untouched.
    _get.lds_ollama_guard = _post.lds_ollama_guard = True
    monkeypatch.setattr(_requests, 'get', _get)
    monkeypatch.setattr(_requests, 'post', _post)
