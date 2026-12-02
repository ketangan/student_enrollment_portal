import json
import subprocess
from unittest.mock import MagicMock

import pytest

from testing.browser import browser_endpoint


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
