"""Private, read-only access to local visual evidence; never available hosted."""
import json
from pathlib import Path

from django.conf import settings
from django.http import FileResponse, Http404
from django.shortcuts import render
from django.views.decorators.http import require_GET

from core.views_ops import ops_required


def available(request):
    return (settings.DEBUG and request.get_host().split(':')[0] in {'localhost', '127.0.0.1'}
            and request.META.get('REMOTE_ADDR') in {'127.0.0.1', '::1'})


def root():
    return Path(settings.BASE_DIR) / 'local-artifacts' / 'ui-baselines'


def report_path(run_id):
    base = root().resolve()
    path = (base / run_id).resolve()
    if path.parent != base or not path.is_dir():
        raise Http404
    return path


@require_GET
@ops_required
def index(request):
    if not available(request):
        raise Http404
    reports = []
    if root().is_dir():
        for folder in sorted(root().iterdir(), reverse=True):
            if folder.is_symlink() or not folder.is_dir():
                continue
            try:
                data = json.loads((folder / 'report.json').read_text())
                reports.append({'id': folder.name, 'title': data['title'],
                                'generated': data['generatedAt'], 'summary': data['summary']})
            except (OSError, ValueError, KeyError):
                continue
    selected = request.GET.get('run', reports[0]['id'] if reports else '')
    if selected and selected not in {row['id'] for row in reports}:
        raise Http404
    response = render(request, 'ops/visual_baselines.html', {
        'active_nav': 'visual_baselines', 'reports': reports, 'selected': selected,
    })
    response['Cache-Control'] = 'private, no-store'
    return response


@require_GET
@ops_required
def asset(request, run_id, filename):
    if not available(request):
        raise Http404
    directory = report_path(run_id)
    try:
        report = json.loads((directory / 'report.json').read_text())
        allowed = {'index.html'}
        for row in report['rows']:
            for capture in (row.get('reference'), row.get('candidate'), row.get('pixels')):
                if capture and capture.get('image'):
                    allowed.add(capture['image'])
                    allowed.update(region['image'] for region in capture.get('regionImages', []))
    except (OSError, ValueError, KeyError):
        raise Http404
    candidate = (directory / filename).resolve()
    if (filename not in allowed or candidate.parent != directory or not candidate.is_file()
            or (filename != 'index.html' and candidate.suffix.lower() not in {'.jpg', '.png'})):
        raise Http404
    response = FileResponse(candidate.open('rb'))
    response['Cache-Control'] = 'private, no-store'
    response['X-Content-Type-Options'] = 'nosniff'
    response['Content-Security-Policy'] = "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; frame-ancestors 'self'; base-uri 'none'; form-action 'none'"
    return response
