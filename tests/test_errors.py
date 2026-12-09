"""errors: err_msg against the page's errMsg (texts printed by fix3 in Node), retryable and redact."""
import pytest

from canon_beat_mapper.errors import TRANSIENT, ApiError, LlmError, err_msg, redact, retryable
from canon_beat_mapper.jscompat import js_json

# Texts that do not depend on the engine.
COMMON = {
    'prompt_too_large': 'That text is too long for one request. Try a shorter text or a summary.',
    'empty': 'No beats were found in that text.',
    'no_key': 'No Claude API key is set. Add one in Engines.',
    'auth': 'The Claude API key was rejected. Check it in Engines.',
    'context_full': 'The text did not fit in Ollama’s context, so Ollama cut part of it. Raise the context size '
                    '(num_ctx) in Engines, or use a shorter text.',
    'bad_request': 'The request was rejected.',
    'gone': 'The project or text was removed.',
    'save_failed': 'The result could not be saved.',
    'notext': 'This text is empty.',
    'noorig': 'The original has not been analysed yet.',
    'nofic': 'This fanfic has not been analysed yet.',
}
BY_ENGINE = {
    'api': {
        'rate_limited': 'The Claude API is busy or a usage limit was reached.',
        'overloaded': 'The Claude API is overloaded right now.',
        'invalid_json': "The Claude API's reply could not be read as data, twice.",
        'refused': 'The Claude API declined to analyse this text.',
        'empty_completion': 'The Claude API returned nothing.',
        'truncated': 'The reply was cut off before it finished. Try a shorter text.',
        'model_not_found': 'That model is not available to this API key. Pick another in Engines.',
        'unreachable': 'Could not reach the Claude API.',     # fix3: '... or the local server.' (D23)
        'timeout': 'The Claude API took too long to answer.',
        'api_error': 'The Claude API returned an error.',
    },
    'ollama': {
        'rate_limited': 'Ollama is busy or a usage limit was reached.',
        'overloaded': 'Ollama is overloaded right now.',
        'invalid_json': "Ollama's reply could not be read as data, twice.",
        'refused': 'Ollama declined to analyse this text.',
        'empty_completion': 'Ollama returned nothing.',
        'truncated': 'The reply was cut off. Raise the context size (num_ctx) in Engines, or use a shorter text.',
        'model_not_found': 'That model is not installed in Ollama. Pull it with “ollama pull”, or pick another in '
                           'Engines.',
        'unreachable': 'Could not reach Ollama. Is it running?',
        'timeout': 'Ollama took too long to answer.',
        'api_error': 'Ollama returned an error.',
    },
    'quick': {
        'rate_limited': 'Claude is busy or a usage limit was reached.',
        'overloaded': 'Claude is overloaded right now.',
        'invalid_json': "Claude's reply could not be read as data, twice.",
        'refused': 'Claude declined to analyse this text.',
        'empty_completion': 'Claude returned nothing.',
        'truncated': 'The reply was cut off before it finished. Try a shorter text.',
        'model_not_found': 'That model is not available to this API key. Pick another in Engines.',
        'unreachable': 'Could not reach Claude.',
        'timeout': 'Claude took too long to answer.',
        'api_error': 'Claude returned an error.',
    },
}
WITH_DETAIL = {'bad_request', 'api_error', 'unreachable', 'refused', 'model_not_found', 'save_failed', 'empty',
               'empty_completion'}


@pytest.mark.parametrize('eng', BY_ENGINE)
def test_err_msg_texts(eng):
    for code, text in {**COMMON, **BY_ENGINE[eng]}.items():
        assert err_msg(LlmError(code), eng) == text, code


@pytest.mark.parametrize('eng', BY_ENGINE)
def test_err_msg_extra(eng):
    for code, text in {**COMMON, **BY_ENGINE[eng]}.items():
        expected = text + ' detail' if code in WITH_DETAIL else text
        assert err_msg(LlmError(code, 'detail'), eng) == expected, code


def test_err_msg_unknown_codes():
    assert err_msg(LlmError('weird', 'detail'), 'api') == 'Analysis failed (weird). detail'
    assert err_msg(LlmError('weird'), 'api') == 'Analysis failed (weird).'
    assert err_msg(LlmError(None, 'detail'), 'api') == 'Analysis failed. detail'
    assert err_msg(LlmError('error', 'boom'), 'quick') == 'Analysis failed (error). boom'
    # a Claude API job without the anthropic package: the install hint, not "Analysis failed"
    no_sdk = 'Install the anthropic package (pip install anthropic)'
    assert err_msg(LlmError('no_sdk', no_sdk), 'api') == no_sdk
    # the claude.ai-only codes are gone with that engine (D14)
    for code in ('not_granted', 'not_available', 'sampling_disabled', 'session_expired'):
        assert err_msg(LlmError(code), 'api') == f'Analysis failed ({code}).'


def test_err_msg_message_rules():
    long = 'x' * 170 + ' ' + 'y' * 20
    assert err_msg(LlmError('api_error', long), 'ollama') == 'Ollama returned an error. ' + long[:179] + '…'
    e = LlmError('weird')
    e.message = 42                       # errMsg adds only string messages
    assert err_msg(e, 'api') == 'Analysis failed (weird).'


def test_llm_error_fields():
    e = LlmError('api_error', 'Bad gateway', 502)
    assert (e.code, e.message, e.status, str(e)) == ('api_error', 'Bad gateway', 502, 'Bad gateway')
    e = LlmError('timeout', status=0)
    assert (e.message, e.status, str(e)) == ('', None, 'timeout')


def test_api_error_fields():
    e = ApiError(409, 'stale', 'Open it again.')
    assert (e.status, e.code, e.message, e.headers, str(e)) == (409, 'stale', 'Open it again.', {}, 'Open it again.')
    assert ApiError(405, 'invalid', 'No.', {'Allow': 'GET'}).headers == {'Allow': 'GET'}


def test_retryable():
    assert TRANSIENT == {'rate_limited', 'overloaded', 'timeout', 'unreachable', 'api_error'}
    assert not retryable('api_error', 400) and not retryable('api_error', 404) and not retryable('api_error', 499)
    for status in (408, 409, 500, 503, None, 0, 200):
        assert retryable('api_error', status), status
    assert retryable('rate_limited', 429) and retryable('overloaded', 529) and retryable('timeout', None)
    assert retryable('unreachable', None)
    for code in ('auth', 'no_key', 'refused', 'truncated', 'error', 'cancelled', None):
        assert not retryable(code, 500), code


def test_redact():
    key = 'sk-ant-secret-0123'
    text = f'{{"error":"bad key {key}","again":"{key}"}}'
    assert redact(text, [key, None, '']) == '{"error":"bad key …","again":"…"}'
    quoted = 'ab"cd\\ef'                 # appears JSON-escaped in a serialised body
    body = js_json({'error': f'key {quoted} rejected', 'raw': quoted})
    assert quoted not in body
    out = redact(body, [quoted])
    assert out == '{"error":"key … rejected","raw":"…"}'
    assert redact('short abc1234', ['abc1234']) == 'short abc1234'     # under 8 characters: kept
    assert redact('emoji 😀😀😀😀x', ['😀😀😀😀']) == 'emoji …x'            # 8 UTF-16 units
    assert redact('nothing here', ['sk-ant-secret-0123']) == 'nothing here'
