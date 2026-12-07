import json
import subprocess
from unittest.mock import MagicMock
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from testing.browser import browser_endpoint, drain_server_requests
from django.core.signals import request_started, request_finished


def test_browser_cleanup_waits_for_server_request_completion():
    started, release, waiting, drained = Event(), Event(), Event(), Event()

    def handler():
        request_started.send(sender=None, environ={'SERVER_PORT': '8002', 'PATH_INFO': '/preview/'})
        started.set()
        try:
            assert release.wait(5)
        finally:
            request_finished.send(sender=None)

    def browser_lifecycle(pool):
        with drain_server_requests('http://localhost:8002'):
            task = pool.submit(handler)
            assert started.wait(5)
            waiting.set()
        drained.set()
        task.result()

    with ThreadPoolExecutor(max_workers=2) as pool:
        lifecycle = pool.submit(browser_lifecycle, pool)
        try:
            assert waiting.wait(5)
            assert not drained.is_set()
        finally:
            release.set()
        lifecycle.result(timeout=5)
    assert drained.is_set()


def test_browser_cleanup_is_bounded_and_disconnects_after_failure():
    before = (len(request_started.receivers), len(request_finished.receivers))
    with pytest.raises(RuntimeError, match='/preview/'):
        with drain_server_requests('http://localhost:8002', timeout=0):
            request_started.send(sender=None, environ={'SERVER_PORT': '8002', 'PATH_INFO': '/preview/'})
    assert (len(request_started.receivers), len(request_finished.receivers)) == before


def test_browser_cleanup_ignores_other_servers_and_preserves_test_errors():
    with pytest.raises(ValueError, match='original failure'):
        with drain_server_requests('http://localhost:8002', timeout=0):
            request_started.send(sender=None, environ={'SERVER_PORT': '9000'})
            request_finished.send(sender=None)
            raise ValueError('original failure')


@pytest.mark.parametrize('failure', [None, 'timeout', 'version', 'cleanup'])
def test_browser_server_lifecycle(monkeypatch, failure):
    process = MagicMock()
    process.stdout.readline.return_value = json.dumps({'endpoint': 'ws://127.0.0.1:1234', 'version': '1.57.0'})
    selector = MagicMock()
    selector.__enter__.return_value = selector
    selector.select.return_value = [] if failure == 'timeout' else [True]
    monkeypatch.setattr('testing.browser.subprocess.Popen', lambda *a, **kw: process)
    monkeypatch.setattr('testing.browser.selectors.DefaultSelector', lambda: selector)
    monkeypatch.setattr('testing.browser.version', lambda name: '0.0.0' if failure == 'version' else '1.57.0')
    if failure == 'cleanup':
        process.wait.side_effect = [subprocess.TimeoutExpired('node', 15), 0]
    fixture = browser_endpoint.__wrapped__()
    if failure in ('timeout', 'version'):
        with pytest.raises(RuntimeError):
            next(fixture)
    else:
        assert next(fixture) == 'ws://127.0.0.1:1234'
        fixture.close()
    process.stdin.close.assert_called_once()
    process.stdout.close.assert_called_once()
    assert process.kill.call_count == (1 if failure == 'cleanup' else 0)
