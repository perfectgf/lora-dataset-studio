"""Typed refusals: preserve API messages/statuses, expose only fixed categories."""


class TrainingAlreadyRunning(ValueError):
    usage_error_code = 'busy'
    usage_error_reason = 'training_already_running'


class CaptionBackendUnavailable(RuntimeError):
    usage_error_code = 'unavailable'
    usage_error_reason = 'caption_backend_unavailable'


class BankInputError(ValueError):
    usage_error_code = 'invalid_input'

    def __init__(self, message, reason):
        super().__init__(message)
        self.usage_error_reason = reason


class TrainingRefusal(ValueError):
    """A local training launch, resume or queue request refused before any work.

    Still a ValueError: the API answer (400, confirm markers included) and every
    existing `except ValueError` stay as they were. The reason names WHICH check
    refused it (usage_statistics.TRAINING_REFUSAL_REASONS)."""
    usage_error_code = 'invalid_input'

    def __init__(self, message, reason):
        super().__init__(message)
        self.usage_error_reason = reason


class TrainingUnavailable(RuntimeError):
    """The same, for a refusal about this machine's trainer itself (409)."""
    usage_error_code = 'conflict'

    def __init__(self, message, reason):
        super().__init__(message)
        self.usage_error_reason = reason


class LocalLlmUnavailable(RuntimeError):
    """The local vision engine (Ollama or LM Studio) cannot answer, and what is missing.

    Raised by a strict vision call (the first image of a caption pass, Describe)
    once LDS has done what it can: start the server, load the model. ``cause`` is
    closed (CAUSES) and picks both the statistics reason and the one place that
    fixes it, Setup's local-LLM step; the message is the sentence the user reads.
    A RuntimeError, so every caller that handled the old untyped error still does.
    """
    CAUSES = ('missing', 'stopped', 'model_missing', 'failed', 'timeout')
    _USAGE = {
        'missing': ('unavailable', 'vision_engine_missing'),
        'stopped': ('unavailable', 'vision_engine_stopped'),
        'model_missing': ('unavailable', 'vision_model_missing'),
        'failed': ('operation_failed', 'vision_engine_failed'),
        'timeout': ('timeout', 'vision_engine_timeout'),
    }

    # What LDS can do about it in one click, when anything: install the Ollama
    # runtime, or pull the vision model chosen in Settings (Setup's own actions).
    FIXES = ('install_ollama', 'pull_model')

    def __init__(self, message, cause, fix=None):
        super().__init__(message)
        self.cause = cause if cause in self.CAUSES else 'failed'
        self.fix = fix if fix in self.FIXES else None
        self.usage_error_code, self.usage_error_reason = self._USAGE[self.cause]

