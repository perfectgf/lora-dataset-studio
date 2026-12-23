# Usage statistics: maintainer setup

This is an optional product feedback channel for participating **installations**.
It does not count identified people or all LDS users. Refusals, old versions,
offline operation, reinstalls, shared servers and cloned data folders affect
coverage. The dashboard must use that wording.

## Before connecting a public build

Create a dedicated LDS project in PostHog Cloud **EU**. Label disposable trial
installations with `LDS_USAGE_ENVIRONMENT=test`. Keep the product dashboard private and
leave paid upgrades, session replay, autocapture and automatic error capture off.
Only the three manual event types below are needed. The free plan lists one year
of event retention, but enforcement is a gradual rollout: while the project's
`events_retention_enforced` is false, no older events are removed. PostHog does
not offer a shorter custom period. The user notice discloses this limitation;
it does not promise a deletion deadline. See the
[provider's policy](https://posthog.com/docs/data/events-retention).

Review the processing agreement and the provider's IP/access-log handling.
Network receivers see the connection's IP even though LDS does not include an
IP address in event properties and requests that GeoIP enrichment be disabled.
Do not describe persistent random IDs as fully anonymous data.

`backend/app/usage_statistics_config.json` contains the approved **public ingestion
token** for the LDS EU project. This connects the optional consent flow without
requiring users to configure a service. Clearing `project_token` hides the consent
banner and prevents collection from being enabled. For a local integration trial,
set `LDS_USAGE_PROJECT_TOKEN` and start the isolated development installation.
Never use a personal/admin API key in LDS. The collector host is fixed to the
EU ingestion endpoint; application requests cannot override it.

A connected distribution needs its approved public ingestion configuration in
the release artifact. Do not ask end users to create PostHog accounts or enter
keys. Any change to the project, policy version, retention policy or environment invalidates
an earlier enabled choice; an explicit refusal stays remembered. The maintainer
must revise the policy and notice if the plan or retention terms change.

`LDS_USAGE_DISABLED=1` disables collection regardless of a saved choice. No
remote feature flags or tracking scripts are loaded. The application remains
usable without the analytics service.

## Events and exact meaning

| Event | Meaning | Specific properties |
|---|---|---|
| `lds_active_day` | One UTC day with a trusted visible browser interaction or a selected user operation | None |
| `lds_feature_used` | First interaction with a coarse feature that UTC day | `feature` |
| `lds_action_result` | Outcome of an explicitly instrumented request, bank worker, training run, Studio result, Setup installation, LDS update or plugin change; or a state Setup or the Studio showed | `feature`, `action`, `result`, `error_code`, `error_reason`, `duration_bucket`, `failure_stage`, `execution`, `model_family`, `caption_backend` |

Common properties: `app_version`, `os` (windows/linux/macos/other),
`environment` (`production` by default, or `test` for isolated checks),
`first_active_day` (first activity of this consent/installation ID),
`schema_version`, `$process_person_profile: false`, `$geoip_disable: true`.
The random installation UUID is `distinct_id`. Each event also has its own
stable UUID for transport retries and a UTC timestamp. No names, addresses,
hardware fingerprints, URLs, dataset/job IDs or user-entered text are sent.

`result` is `accepted`, `completed`, `partial`, `failed` or `cancelled`, or, for a state
a page showed, `ready`, `blocked` or `skipped` (see *What Setup and the Studio lack*).
**Accepted is not completed.** Local training requests distinguish `train_start`,
`train_resume` and `train_enqueue`; older builds used the shared action `train`.
A refused training request is failed at the `validation` stage, with
`invalid_input`, or `conflict` when this machine's setup refused it, and names
the check that refused it: no kept images (`training_no_images`), kept images
missing from the dataset folder (`training_images_missing`), fewer kept images
than the family's minimum (`training_too_few_images`), images without a caption
(`training_uncaptioned`), captions failing the quality check
(`training_caption_quality`), captions written in another family's form
(`training_caption_form`), a slider without both of its prompts
(`training_slider_prompts`), not enough free disk space (`low_disk_space`), a
base model that cannot be found or ComfyUI not configured
(`training_base_unavailable`), a custom weights, VAE or text-encoder file not
found (`training_custom_weights`), custom weights whose kind cannot be verified
(`training_weights_unverified`), an AI Toolkit too old for the family or option
(`training_toolkit_outdated`), AI Toolkit not configured
(`training_toolkit_missing`), AI Toolkit's Python unusable or without CUDA
(`training_toolkit_python`), another dataset with the same trigger on the same
base (`training_run_collision`), an invalid training mode or variant
(`training_recipe_invalid`), nothing to resume or an unfinished full-state resume
(`training_resume_unavailable`), a run folder another program keeps open
(`training_run_folder_locked`), or a trainer process that would not start
(`training_start_failed`). Older builds reported every one of them with the reason
`unknown`. Some are questions the person answers (missing captions, caption form,
caption quality, unverified weights): a refusal followed by an accepted launch is
that answer.

Updated builds separately report `train_run` when the observed local process exits:
completed for exit code zero, failed for an error or failed exact-state startup
(`training_resume_failed`), and cancelled for a confirmed Stop. A failed run
carries the cause the server read off the end of its log, as a closed category:
out of GPU memory (`training_gpu_out_of_memory`) or system memory
(`training_ram_out_of_memory`), both with the error code `out_of_memory`; disk
full (`training_disk_full`); model file damaged (`training_model_file_damaged`);
model download failed (`training_model_download_failed`) or gated model refused
(`training_model_access_denied`), both `unavailable`; missing or broken package
(`training_dependency_missing`, code `dependency_missing`); GPU/CUDA error
(`training_gpu_error`); or process killed (`training_process_killed`: a signal or
a Windows crash code with no error written). `training_process_failed` stays
when the log proves none, which is what older builds reported for every failed
run. Its failure stage is the last phase the log shows before the error
(downloading, preparation, generation or training); older builds always said
training. A stopped run carries the phase it had reached in the same way (`unknown`
when its log shows none), as a cancelled cloud run or Studio cell carries its last
observed stage; older builds reported `none` for every one of them. The consent generation is captured before
launch, so withdrawing and re-enabling sharing cannot attribute an old run to a
new identity. No run IDs, exit messages or logs are sent. A server restart loses
its in-memory watcher: recovered runs do not report a final outcome.

Cloud runs report `train_run` from committed core host states: `done` is completed,
`error`/`error_pod_kept` are failed, and `stopped` is cancelled only when the person
asked for the stop. A stop the plugin decided itself (runtime cap, freeze or
upload-stall watchdog) is failed; older builds counted every stop as cancelled.
A failed cloud run carries the class the Cloud Training plugin stamps on the run in
the same commit as its status, from its own wording and the trainer and transport
errors it recorded, never their text: no GPU offer (`cloud_no_offer`), rental
refused (`cloud_rental_refused`), dataset changed after the request
(`cloud_dataset_changed`), LDS restarted before the pod existed
(`cloud_app_restarted`), pod never ready (`cloud_pod_boot_failed`), pod lost
(`cloud_pod_lost`), upload failed (`cloud_upload_failed`), gated base refused
(`cloud_base_access_denied`), out of memory (`cloud_out_of_memory`), disk full on
this computer (`cloud_local_disk_full`) or on the pod (`cloud_pod_disk_full`), no
progress (`cloud_no_progress`), runtime cap reached (`cloud_runtime_cap`), another
trainer error (`cloud_trainer_error`), or checkpoint download failed
(`cloud_checkpoint_download_failed`). A run without one of these classes, such as
a run from an older Cloud Training plugin, stays `cloud_training_failed`.

Studio reports `generate` as completed only after its result image is saved, not
when ComfyUI finishes. The stage of a failed Studio cell is read on its job's
queue row: `queued` while no worker had taken it, `preparation` once taken,
`generation` once its workflow was sent to ComfyUI, and `saving` once ComfyUI had
finished, where the failure is `studio_result_save_failed` (result retrieval or
saving). The queue worker updates that row with bulk updates, which the observer
does not see, so older builds left almost every Studio failure at `queued`. A
failure names ComfyUI unreachable (`studio_comfyui_unreachable`), the workflow
refused by ComfyUI (`studio_workflow_refused`) or ComfyUI restarted and lost the
render (`studio_comfyui_restarted`), recognised by the fixed label LDS itself puts
at the start of the job's error, never by the rest of its text; otherwise it stays
`studio_generation_failed`. A render the person cancelled is cancelled, not failed.
The core observes these committed database states; the only plugin part is the
failure class Cloud Training stamps on its run.
Rolled-back transactions and released savepoints without an outer commit emit
nothing. Only new operations captured under the same consent generation qualify;
the bounded in-memory tracker does not backfill or persist run identifiers.
Bank requests report acceptance
and the selected bank worker separately reports its terminal result: filter out
accepted rows when calculating terminal failure rates. Caption and import skips
are marked partial/failed where the service exposes their counts. An import that
skipped files carries the dominant cause of those skips (`import_file_unreadable`:
unreadable or unsupported format; `import_file_too_large`: over the image size
budget), counted by the server without any file name; an import refused with an
HTTP error never carries one, so the two stay apart. Older builds reported both
as `operation_failed`/`unknown`. A caption pass whose local vision engine could
not answer carries what was missing, from the engine's state and never its
message: `vision_engine_missing` (not installed), `vision_engine_stopped` (not
running and not startable), `vision_model_missing` (model not downloaded), all at
the `preparation` stage, or `vision_engine_failed` / `vision_engine_timeout` (an
error answer, no answer in time) at `generation`. A Dataset or Bank caption pass
that ran but whose engine refused images (partial, or failed when none was
captioned) carries `caption_images_skipped`. Older builds
reported the first three as `caption_backend_unavailable` when JoyCaption was also
unavailable, and every one of them as `operation_failed`/`unknown` otherwise.

`error_reason` is an additional closed category, not an exception message. It
distinguishes known refusals such as training already running, a caption backend
unavailable, GPU/dataset/bank occupied, a missing/unusable bank folder, which check
refused a training request, or why an import skipped files, and known failures:
why a caption pass could not use its vision engine, or why a local or cloud
training run or a Studio cell failed. The
allowlist in `usage_statistics.py` is checked both when recording and before
sending. Older pending events without this property remain valid. Unknown reasons
stay unknown; the dashboard must not reinterpret historical `busy` or
`invalid_input` events as a proven cause. API status codes and messages stay
compatible; the statistics use typed refusals rather than matching free text.

Policy/schema version 2 requires a fresh opt-in for previously enabled installs;
saved refusals remain disabled. `failure_stage` is a closed phase category, such
as preparation, uploading, training, generation, installing or saving, and is `none`
for a result that is neither a failure nor a cancellation. It describes the last observed phase, not a proven root cause.
`execution` is local/cloud/unknown. `model_family` accepts only known family keys,
never a checkpoint name. `caption_backend` is ollama/lmstudio/unknown. Every
category is validated again at send time; missing or unrecognized context stays
unknown. No exception text, request body, engine URL or model path is transmitted.

Features cover the core datasets, bank, training, studio, gallery, setup,
plugins/settings, guide and LDS Cloud (`lds_cloud`) surfaces. A feature interaction
does not prove a successful operation. Any page an enabled plugin adds is reported as
`plugin_pages`: the browser compares its address with the routes plugins registered and
sends only that name. Plugin routes and names are not captured; the generic Plugins
settings surface is only reported as `plugins`. The complete
request allowlist is `backend/app/usage_statistics_hooks.py`; committed Studio
and cloud state observation is in `backend/app/usage_lifecycle.py`. Its timestamps
measure request/worker duration, not GPU-only execution. Export completion means
the archive was built, not proof that the browser saved it.

Durations above ten minutes are `10_to_30m`, `30_to_60m`, `1_to_3h`, `3_to_8h` and
`over_8h`; older builds reported all of them as `over_10m`.

### What Setup and the Studio lack

These are states, not failures: `ready`, `blocked` with a cause, or `skipped` when the
person chose to continue without the tool. They are read off answers LDS already gave to
a page (`backend/app/services/readiness_usage.py`), without any extra check, and
reported once per UTC day and outcome, only once that page has seen a real interaction
that day. They are kept in memory until then, never in the outbox. Nothing read before the
person agrees is kept: agreeing reads the answer the open page shows once more, so that a
first launch, which asks after its page loaded, reports them too.

| Feature and action | From | Causes |
|---|---|---|
| `setup` `step_images` | capabilities | `image_engine_missing` |
| `setup` `step_comfyui` | capabilities | `comfyui_not_configured`, `comfyui_unreachable`, `comfyui_slow`, `comfyui_folder_invalid`, `image_model_missing`, `image_model_damaged`, `comfyui_nodes_missing` |
| `setup` `step_vision` | capabilities | `vision_engine_missing`, `vision_engine_stopped`, `vision_model_missing` |
| `setup` `step_quality` | capabilities | `quality_tools_missing` |
| `setup` `step_trainer` | capabilities | `training_toolkit_missing`, `training_toolkit_python` |
| `setup` `install_trainer` | the AI Toolkit dry run | `machine_unsupported`, `low_disk_space`, `python_missing`, `install_folder_unusable`, `work_in_progress` |
| `studio` `comfyui` | capabilities | `comfyui_not_configured`, `comfyui_unreachable`, `comfyui_slow` |
| `studio` `models` | the model check of the Studio page, with its `model_family` | `image_model_missing`, `image_model_damaged`, `image_model_setting_invalid`, `comfyui_nodes_missing` |

SDXL and Krea publish no model check before a launch, so they report no `studio` `models`.
`machine_unsupported` covers Docker, macOS, Windows on ARM and an absent, too old or
unsupported GPU driver alike: which one it was is not sent.

The Studio keeps its Generate button off while model files are missing, so `models` is
the only trace of that block. A launch LDS turns away is one `studio` `generate` failed
at the `validation` stage, with one of the causes above, `comfyui_restart_needed` or
`gpu_busy`. An accepted launch is not reported by itself: each of its images is.

### Installations, updates and plugin changes

A Setup installation is `accepted`, then `completed`, `failed` or `cancelled`, as the kind
of component it installs: `install_trainer`, `install_vision_engine`,
`install_vision_model`, `install_quality_tools`, `install_image_model`,
`install_comfyui_nodes` or `install_plugin_tool`. One refused before any work is failed at
the `validation` stage. An accepted installation without an outcome was interrupted by a
stopped server.

`settings` `update`, `plugins` `install` and `plugins` `update` are accepted when the
new files are ready, or being downloaded for a packaged LDS; their outcome is the next
start. A completed update means LDS started again, a completed plugin change that
plugins loaded with it, `plugin_start_failed` that its trial start was rolled back. An
accepted update that no completed or failed one follows points at a version that did not start.
Finding nothing newer, reading a package before confirming it, and updating through git,
Pinokio or Docker outside LDS are not reported.

A failure names one closed cause: `network_unavailable`, `access_denied` (401 or 403),
`download_refused`, `low_disk_space`, `file_locked`, `package_unavailable` (pip found or
built no suitable package), `python_missing`, `git_missing`, `check_failed` (what arrived
did not pass its check), `manual_steps_needed`, `local_changes`, `work_in_progress`,
`managed_elsewhere` (Docker or Pinokio), `machine_unsupported`, `install_folder_unusable`
or `plugin_incompatible`. It comes from the exception's type and codes, or from fixed
patterns in the end of the install log (`backend/app/services/install_usage.py`): no line
of a log, package, plugin, file or address is sent. Anything else stays `unknown`.

## Dashboard definition

Create a private dashboard called **LDS — Product usage**, with these insights:

Every insight must filter `environment = production` to exclude synthetic checks.

1. **Active installations, last 7 days**: unique `distinct_id` with
   `lds_active_day` in the last seven days. Repeat over 30 days; never sum daily
   unique counts to calculate monthly uniques.
2. **Daily active installations**: daily unique `distinct_id` of `lds_active_day`.
3. **Features used**: unique installations of `lds_feature_used`, broken down by
   `feature`, over 30 days. Use unique installations rather than raw event volume.
4. **Operation outcomes**: `lds_action_result` broken down by `result` and action.
   Display accepted separately from terminal outcomes.
5. **Failures and affected installations**: `lds_action_result` filtered to
   failed/partial, broken down by `error_code`, `error_reason`, `feature`, `action`, `app_version` and `os`.
   Show affected installations as well as operation counts.
6. **Return on day 7**: cohort by `first_active_day`, returning event
   `lds_active_day` exactly seven UTC dates later. Include only cohorts old enough
   to have a fully completed seventh UTC day, with first activity in the last
   180 days. First observed activity is not necessarily
   the software's installation date. Use the same rule for day 30 once available.
7. **Operation durations**: counts by feature, action, outcome and duration bucket.
   Keep accepted request durations separate from terminal worker/run durations;
   these are approximate request/run times, not GPU-only timings.
8. **Where Setup stops**: unique installations by `setup` `step_*` action and
   `error_reason`, taking the last state of each installation: an earlier `blocked` that
   became `ready` is progress.
9. **What blocks the Studio**: unique installations with `studio` `comfyui`, `models` or
   failed `generate`, by `error_reason` and `model_family`.
10. **Stopped trainings**: cancelled `train_run` by `failure_stage` and `duration_bucket`.
11. **Installations and updates**: accepted, completed and failed `install_*`, `install`
    and `update`, by `error_reason` and `app_version`.

Never count `ready`, `blocked` or `skipped` in a failure or success rate.

The service sends no historical local activity at opt-in. Background polls or an
idle open server do not create active days. A later opt-out and opt-in generates
a fresh identity, so it starts a new cohort.

## Reliability and revocation

The outbox and preferences live in `data/usage-statistics.json` (under the
configured `LDS_DATA_DIR`). Writes atomically replace the file. The outbox is
limited to 500 events, seven days, five attempts per event and 50 events per batch.
The daemon wakes every minute, or at once when an update is about to restart LDS, and uses bounded exponential backoff, a three-second
connect timeout and five-second read timeout. No HTTPS is performed by business
operations. A failing collector cannot block imports, captions or rendering.

The same file keeps, for at most seven days, the kind and time of an accepted update or
plugin change until the next start reports its outcome; it names no version or plugin.

Turning sharing off clears the identifier, pending events, that marker and dedupe history.
An HTTPS send already in flight is allowed to finish before the opt-out response;
after that response no old batch can start. Existing remote events are not
deleted by opting out. Captured consent generations prevent an operation begun
before opt-in, or before an opt-out/opt-in cycle, from reporting its completion
under the new consent. A corrupt preference file fails closed.

The ingestion token is a public write capability, not authenticated proof of a
real installation. Keep administration keys out of distributed code. Monitor
unexpected volume and use service-side limits/filters; don't promise bot-proof
or exact population counts. Rate/queue limits mean delivery is best effort.

## Verification before release

The targeted consent/outbound-schema tests run with
`python -m pytest backend/tests/test_usage_statistics.py -q` and never contact
PostHog. TESTING app factories do not start the sender thread.

Before a connected release, use a separate consenting disposable installation to
verify actual event receipt, the retention disclosure, dashboard privacy and
the visible consent/withdrawal flow. Do not send the maintainer's real library
or capture real images as test data. Project/dashboard provisioning is separate
from these local tests; a successful local test is not proof of cloud ingestion.

Protocol references: [PostHog capture API](https://posthog.com/docs/api/capture),
[privacy controls](https://posthog.com/docs/privacy).
