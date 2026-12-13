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
