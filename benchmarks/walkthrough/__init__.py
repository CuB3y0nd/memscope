"""Local, bounded example of the SDK, Workbench and isolated repair path."""


class Stopped(RuntimeError):
    """An expected end to the exercise with a safe explanation for the desk."""


def failure_cause(error: BaseException) -> BaseException:
    """Unpack a single task failure without discarding independent failures."""
    while isinstance(error, BaseExceptionGroup) and len(error.exceptions) == 1:
        error = error.exceptions[0]
    return error
