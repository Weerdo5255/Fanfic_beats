"""Errors: the HTTP error of a route, the error of a model call or job, and the texts the page shows for them."""
from __future__ import annotations

from .jscompat import js_json, trunc, u16len


class ApiError(Exception):
    """An HTTP error answer: status plus {"error": {"code", "message"}} (and extra response headers)."""

    def __init__(self, status: int, code: str, message: str, headers: dict | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.headers = headers or {}


class LlmError(Exception):
    """An error of a model call, the analysis pipeline or a job. `status` is the provider's HTTP status, if any."""

    def __init__(self, code: str, message: str = '', status: int | None = None) -> None:
        super().__init__(message or code)
        self.code = code
        self.message = message
        self.status = status or None


# Codes a job retries after a wait (30 s, 2 min, 5 min).
TRANSIENT = frozenset({'rate_limited', 'overloaded', 'timeout', 'unreachable', 'api_error'})

# Codes whose page text is followed by the error's own message.
_WITH_DETAIL = frozenset({'bad_request', 'api_error', 'unreachable', 'refused', 'model_not_found', 'save_failed',
                          'empty', 'empty_completion'})


def retryable(code: str, status: int | None) -> bool:
    """Whether a job that failed with this code is tried again: transient codes, except an api_error whose
    provider status is a client error (4xx) other than 408 and 409. A status below 400 never makes it final: the
    JavaScript rule is `status < 500`, but there no such error carries a status below 400 (an error event inside a
    stream that began with HTTP 200 has none)."""
    return code in TRANSIENT and not (code == 'api_error' and status is not None and 400 <= status < 500
                                      and status not in (408, 409))


def _text(code: str | None, eng: str) -> str | None:
    # One literal per text, written as the page shows it, so the string checks find each one verbatim.
    who = 'Ollama' if eng == 'ollama' else 'The Claude API' if eng == 'api' else 'Claude'
    ollama = eng == 'ollama'
    return {
        'rate_limited': f'{who} is busy or a usage limit was reached.',
        'overloaded': f'{who} is overloaded right now.',
        'prompt_too_large': 'That text is too long for one request. Try a shorter text or a summary.',
        'invalid_json': f"{who}'s reply could not be read as data, twice.",
        'refused': f'{who} declined to analyse this text.',
        'empty_completion': f'{who} returned nothing.',
        'empty': 'No beats were found in that text.',
        'no_key': 'No Claude API key is set. Add one in Engines.',
        'no_sdk': 'Install the anthropic package (pip install anthropic)',
        'auth': 'The Claude API key was rejected. Check it in Engines.',
        'context_full': 'The text did not fit in Ollama’s context, so Ollama cut part of it. Raise the context size (num_ctx) in Engines, or use a shorter text.',
        'truncated': 'The reply was cut off. Raise the context size (num_ctx) in Engines, or use a shorter text.' if ollama else 'The reply was cut off before it finished. Try a shorter text.',
        'model_not_found': 'That model is not installed in Ollama. Pull it with “ollama pull”, or pick another in Engines.' if ollama else 'That model is not available to this API key. Pick another in Engines.',
        'unreachable': 'Could not reach Ollama. Is it running?' if ollama else 'Could not reach the Claude API.' if eng == 'api' else 'Could not reach Claude.',
        'timeout': f'{who} took too long to answer.',
        'bad_request': 'The request was rejected.',
        'api_error': f'{who} returned an error.',
        'gone': 'The project or text was removed.',
        'save_failed': 'The result could not be saved.',
        'notext': 'This text is empty.',
        'noorig': 'The original has not been analysed yet.',
        'nofic': 'This fanfic has not been analysed yet.',
    }.get(code)


def err_msg(e: LlmError, eng: str) -> str:
    """The text a failed or waiting job shows (the page's errMsg); `eng` is the job's engine."""
    c = e.code
    m = _text(c, eng)
    extra = ''
    if isinstance(e.message, str) and e.message and (m is None or c in _WITH_DETAIL):
        extra = ' ' + trunc(e.message, 180)
    return (m or f'Analysis failed{f" ({c})" if c else ""}.') + extra


def redact(text: str, keys: list[str]) -> str:
    """Replaces every key of at least 8 characters by '…', as written raw and as written inside a JSON string."""
    for k in keys:
        if k and u16len(k) >= 8:
            text = text.replace(k, '…')
            escaped = js_json(k)[1:-1]
            if escaped != k:
                text = text.replace(escaped, '…')
    return text
