"""Engines: provider probes, engine states and defaults, the config payload, model lists and connection tests
(server.md 6.8.1-6.8.3 and 12, llm.md 3.2-3.3).

Probe state is guarded by the Engines lock, a leaf: probes run on their own daemon threads with no lock held, store
their result under the lock, and call `publish()` after releasing it.
"""
from __future__ import annotations

import logging
import os
import threading
from collections.abc import Callable
from concurrent.futures import Future
from typing import Any

from . import providers
from .jscompat import now_iso, now_ms, u16slice
from .model import ENGINES, SERVER_ENGINES
from .providers import anthropic, ollama
from .settings import PROVIDERS, Settings

log = logging.getLogger(__name__)

PROBE_MAX_AGE_MS = 60_000
SERVER_VERSION = '2.0.0'
_PROVIDER = {'api': 'anthropic', 'anthropic': 'anthropic', 'ollama': 'ollama'}


def _blank() -> dict:
    return {'ready': None, 'error': '', 'checkedAt': None, 'checkedMs': 0, 'models': [], 'version': '',
            'inflight': None, 'since': 0, 'gen': 0}


def _visible(p: dict) -> tuple:
    return p['ready'], p['error'], p['models'], p['version']


class Engines:
    """What the server knows about its engines: the last probe of each provider and the remembered choices."""

    def __init__(self, settings: Settings, prefs: Any, publish: Callable[[], None]) -> None:
        self.settings = settings
        self.prefs = prefs
        self.publish = publish
        self._lock = threading.Lock()
        self._probes = {p: _blank() for p in PROVIDERS}
        self._fingerprints: dict[str, str | None] = {p: None for p in PROVIDERS}

    # ------------------------------------------------------------ probes

    def _sync(self, cfg: dict) -> None:
        """Forgets a provider's probe and probes it again when its connection settings (key, URL) changed."""
        fp = {'anthropic': cfg['anthropic']['apiKey'] + '\0' + cfg['anthropic']['baseUrl'],
              'ollama': cfg['ollama']['host'] + '\0' + cfg['ollama']['apiKey']}
        changed = []
        with self._lock:
            for p in PROVIDERS:
                if fp[p] == self._fingerprints[p]:
                    continue
                if self._fingerprints[p] is not None:
                    gen = self._probes[p]['gen'] + 1
                    self._probes[p] = {**_blank(), 'gen': gen}   # a newer probe makes older results stale
                    changed.append(p)
                self._fingerprints[p] = fp[p]
        for p in changed:
            if p == 'anthropic':
                anthropic.clear_clients()
            self._start(p, cfg, 0)
        if changed:
            self.publish()

    def probe(self, provider: str, since_ms: int = 0) -> Future:
        """Probes a provider (server.md 12.1). A probe already in flight is reused if it started at or after
        since_ms; pass now_ms() for a fresh one. The future's result is None once the probe state is stored."""
        cfg = self.settings.config()
        self._sync(cfg)   # first: a settings change starts its own fresh probe
        return self._start(provider, cfg, since_ms)

    def _start(self, provider: str, cfg: dict, since_ms: int) -> Future:
        with self._lock:
            p = self._probes[provider]
            if p['inflight'] is not None and p['since'] >= since_ms:
                return p['inflight']
            p['gen'] += 1
            gen = p['gen']
            fut: Future = Future()
            p['inflight'], p['since'] = fut, now_ms()
        threading.Thread(target=self._run_probe, args=(provider, cfg, gen, fut), name=f'probe-{provider}',
                         daemon=True).start()
        return fut

    def _run_probe(self, provider: str, cfg: dict, gen: int, fut: Future) -> None:
        try:
            r = (anthropic.probe if provider == 'anthropic' else ollama.probe)(cfg)
        except Exception as e:
            log.exception('The %s probe failed', provider)
            r = {'ready': False, 'error': str(e), 'models': []}
        changed = False
        with self._lock:
            p = self._probes[provider]
            if p['gen'] == gen:
                before = _visible(p)
                p.update(r, checkedAt=now_iso(), checkedMs=now_ms())
                changed = _visible(p) != before
            if p['inflight'] is fut:
                p['inflight'] = None
        fut.set_result(None)
        if changed:
            self.publish()

    def refresh_stale(self) -> None:
        """Starts background probes for providers last checked more than 60 s ago."""
        cfg = self.settings.config()
        self._sync(cfg)
        now = now_ms()
        for name in PROVIDERS:
            with self._lock:
                p = self._probes[name]
                stale = p['inflight'] is None and (not p['checkedMs'] or now - p['checkedMs'] > PROBE_MAX_AGE_MS)
            if stale:
                self._start(name, cfg, 0)

    def settings_changed(self, changed: list[str]) -> None:
        """The settings changed (Settings.on_change, run on the scheduler thread): a concurrency change applies to
        queued requests at once, changed connection settings are probed again, and the config is published."""
        providers.pump(self.settings, changed)
        self._sync(self.settings.config())
        self.publish()

    # ------------------------------------------------------------ engines and defaults

    def states(self) -> dict:
        """{api, ollama, quick} -> {ok, why?} from the probe state (D21)."""
        cfg = self.settings.config()
        with self._lock:
            ready_a, ready_o = self._probes['anthropic']['ready'], self._probes['ollama']['ready']
        if not anthropic.sdk_available():
            api = {'ok': False, 'why': 'needs the anthropic package'}
        elif ready_a is True:
            api = {'ok': True}
        elif not cfg['anthropic']['apiKey']:
            api = {'ok': False, 'why': 'no API key'}
        elif ready_a is False:
            api = {'ok': False, 'why': 'key not working'}
        else:
            api = {'ok': True}
        return {'api': api, 'ollama': {'ok': False, 'why': 'not reachable'} if ready_o is False else {'ok': True},
                'quick': {'ok': True}}

    def default_model(self, eng: str) -> str:
        """The remembered model of a server engine ('' = the server's default), '' for quick."""
        return (self.prefs.get()['models'].get(eng) or '') if eng in SERVER_ENGINES else ''

    def server_model(self, eng: str) -> str:
        """The model the server uses when none is chosen (ANTHROPIC_MODEL, OLLAMA_MODEL), '' for quick."""
        cfg = self.settings.config()
        return cfg['anthropic']['model'] if eng == 'api' else cfg['ollama']['model'] if eng == 'ollama' else ''

    def default_engine(self) -> str:
        """The remembered engine if it can run, else the first of api and ollama that can, else quick (D8)."""
        states = self.states()
        prefs = self.prefs.get()

        def ok(e: str) -> bool:
            return states[e]['ok'] and (e != 'ollama' or bool(prefs['models'].get('ollama') or self.server_model(e)))

        e = prefs['engine']
        if e in ENGINES and ok(e):
            return e
        return next((x for x in ('api', 'ollama') if ok(x)), 'quick')

    def defaults(self) -> dict:
        eng = self.default_engine()
        return {'eng': eng, 'model': self.default_model(eng)}

    def remember(self, eng: str, model: str) -> None:
        """Remembers a server engine and its model as the default (the quick engine is never remembered)."""
        if eng not in SERVER_ENGINES:
            return

        def fn(d: dict) -> None:
            d['engine'] = eng
            d['models'][eng] = model
        if self.prefs.update(fn):
            self.publish()

    # ------------------------------------------------------------ routes

    def config_payload(self) -> dict:
        """GET /api/config (section 5.6). Never contains a key."""
        cfg = self.settings.config()
        self._sync(cfg)
        a, o = cfg['anthropic'], cfg['ollama']
        with self._lock:
            pa, po = dict(self._probes['anthropic']), dict(self._probes['ollama'])
        sdk = anthropic.sdk_available()
        prefs = self.prefs.get()
        return {
            'app': 'canon-beat-mapper',
            'version': 1,
            'serverVersion': SERVER_VERSION,
            'envFile': {'path': self.settings.env_path, 'exists': self.settings.env_exists(),
                        'writable': self.settings.env_writable()},
            'anthropic': {
                'keySet': bool(a['apiKey']),
                'keyHint': '…' + u16slice(a['apiKey'], -4) if a['apiKey'] else '',   # never the key itself
                'model': a['model'], 'effort': a['effort'], 'baseUrlCustom': bool(a['baseUrl']),
                'ready': pa['ready'] if sdk else False, 'error': pa['error'] if sdk else anthropic.NO_SDK,
                'checkedAt': pa['checkedAt'], 'sdk': sdk,
            },
            'ollama': {
                'host': o['host'], 'model': o['model'], 'numCtx': o['numCtx'], 'keySet': bool(o['apiKey']),
                'concurrency': o['concurrency'], 'ready': po['ready'], 'error': po['error'], 'models': list(po['models']),
                'version': po['version'], 'checkedAt': po['checkedAt'],
            },
            'overridden': self.settings.overridden(),
            'engines': self.states(),
            'defaults': self.defaults(),
            'prefs': {'engine': prefs['engine'], 'models': {k: prefs['models'].get(k, '') for k in SERVER_ENGINES}},
            'dataDir': os.path.dirname(self.prefs.path),
        }

    def models(self, eng: str) -> dict:
        """GET /api/models: {models} or {models: [], error} (server.md 12.3). eng is api or ollama."""
        provider = _PROVIDER[eng]
        cfg = self.settings.config()
        if provider == 'anthropic' and not anthropic.sdk_available():
            return {'models': [], 'error': anthropic.NO_SDK}
        try:
            return {'models': anthropic.list_models(cfg) if provider == 'anthropic' else ollama.list_models(cfg)}
        except Exception as e:
            err = anthropic.map_error(e, cfg['anthropic']) if provider == 'anthropic' else e
            return {'models': [], 'error': getattr(err, 'message', None) or str(err)}

    def test(self, eng: str) -> dict:
        """POST /api/test: a fresh probe and a sentence about it (server.md 6.8.3). eng is api or ollama."""
        provider = _PROVIDER[eng]
        self.probe(provider, now_ms()).result()
        cfg = self.settings.config()
        with self._lock:
            p = dict(self._probes[provider])
        message = p['error']
        if p['ready'] and provider == 'ollama':
            o, n = cfg['ollama'], len(p['models'])
            has = o['model'] and any(m in (o['model'], o['model'] + ':latest') for m in p['models'])
            message = (f"Connected to Ollama{' ' + p['version'] if p['version'] else ''} at {o['host']}, with {n} "
                       f"model{'' if n == 1 else 's'} installed."
                       + (' Choose a model in Engine settings.' if not o['model'] else f' "{o["model"]}" is ready.'
                          if has else f' "{o["model"]}" is not installed. Pull it with: ollama pull {o["model"]}'))
        elif p['ready']:
            a = cfg['anthropic']
            who = (f"the API key ending {u16slice(a['apiKey'], -4)}" if a['apiKey']
                   else 'credentials from your environment or `ant auth login`')
            message = f"Connected to the Claude API{' at ' + a['baseUrl'] if a['baseUrl'] else ''}, using {who}."
        # the Claude API probe reads only the first model, so its list would replace the full one on the page
        return {'ok': bool(p['ready']), 'message': message, 'models': list(p['models']) if provider == 'ollama' else []}
