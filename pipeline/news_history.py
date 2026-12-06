"""Optional, source-backed historical context for individual news articles."""

from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from html import escape
import re
from urllib.parse import urlsplit


def history_nodes(event):
    return event.get('history', event.get('timeline', []))


def local_today():
    return datetime.now(timezone(timedelta(hours=8))).date()


def node_errors(node, as_of):
    if not isinstance(node, dict):
        return ['history node must be an object']
    errors = []
    value = node.get('date', '')
    try:
        if not re.fullmatch(r'\d{4}(?:-\d{2}(?:-\d{2})?)?', value):
            raise ValueError()
        parts = value.split('-')
        earliest = date(int(parts[0]), int(parts[1]) if len(parts) > 1 else 1,
                        int(parts[2]) if len(parts) > 2 else 1)
        if earliest > as_of:
            errors.append('future history date')
    except (TypeError, ValueError):
        errors.append('history date requires an actual year, month or day')
    if not node.get('text'):
        errors.append('history text is required')
    sources = node.get('sources')
    if not isinstance(sources, list) or not sources:
        errors.append('each history node requires its own evidence')
    else:
        for source in sources:
            url = urlsplit(source.get('url', '')) if isinstance(source, dict) else urlsplit('')
            if url.scheme != 'https' or not url.hostname or url.path in ('', '/'):
                errors.append('history requires a specific HTTPS source')
    return errors


def validate_history(event, as_of=None):
    nodes = history_nodes(event)
    if not isinstance(nodes, list):
        return ['history must be a list']
    return [f'history[{i}]: {error}' for i, node in enumerate(nodes)
            for error in node_errors(node, as_of or local_today())]


def validate_history_enrichment(bundle, patch, existing, as_of):
    """A narrowly scoped background edit cannot re-approve current news claims."""
    allowed = {'event_id', 'change_kind', 'history', 'history_review', 'evidence_notes'}
    errors = []
    if not existing:
        errors.append('history enrichment requires an existing public event')
    if set(patch) - allowed:
        errors.append('history enrichment cannot change current facts, dates, grades or other fields')
    if not patch.get('history') or not patch.get('evidence_notes'):
        errors.append('nonempty sourced history and actual review notes required')
    errors.extend(validate_history(patch, as_of))
    review = patch.get('history_review')
    if not isinstance(review, dict) or not review.get('value_rationale'):
        return errors + ['history relevance rationale required']
    checks = review.get('source_checks')
    if not isinstance(checks, list):
        return errors + ['actual historical source reading records required']
    read = set()
    for check in checks:
        try:
            at = datetime.fromisoformat(check['read_at'].replace('Z', '+00:00'))
            reviewed = datetime.fromisoformat(bundle['reviewed_at'].replace('Z', '+00:00'))
            if (at.tzinfo is None or at > reviewed or check.get('read_status') != 'read'
                    or check.get('supports_claim') is not True or not check.get('original_origin')):
                raise ValueError()
            read.add(check['url'])
        except (KeyError, TypeError, ValueError, AttributeError):
            errors.append('invalid or failed historical source read')
    nodes = patch.get('history', [])
    if not isinstance(nodes, list):
        return errors
    for node in nodes:
        if isinstance(node, dict):
            if not node.get('title'):
                errors.append('new historical nodes require a short summary title')
            sources = node.get('sources', [])
            for source in sources if isinstance(sources, list) else []:
                if isinstance(source, dict) and source.get('url') not in read:
                    errors.append('every historical source must have an actual reading record')
    return errors


def news_filename(identity):
    return sha256(identity.encode()).hexdigest()[:20] + '.html'


def render_history(event):
    nodes = history_nodes(event)
    if not isinstance(nodes, list):
        return ''
    # Existing archives may have incomplete nodes. Never render unsourced history.
    nodes = [n for n in nodes if not node_errors(n, local_today())]
    if not nodes:
        return ''
    result = ['<section class="news-history" aria-label="历史事件时间线">',
              '<h2 style="font-size:18px;font-weight:650;margin:32px 0 22px">历史事件时间线</h2>',
              '<ol style="list-style:none;padding:0;margin:0 0 0 5px">']
    for i, node in enumerate(sorted(nodes, key=lambda n: n['date'])):
        result.append('<li style="position:relative;padding:0 0 28px 28px">')
        result.append('<span aria-hidden="true" style="position:absolute;left:0;top:8px;width:10px;'
                      'height:10px;border-radius:50%;background:#999"></span>')
        if i < len(nodes) - 1:
            result.append('<span aria-hidden="true" style="position:absolute;left:4px;top:20px;'
                          'bottom:-6px;border-left:1px dashed #888"></span>')
        label = node['date'] + (' · ' + str(node['status']) if node.get('status') else '')
        result.append('<p style="margin:0 0 6px"><small style="font-size:14px;color:#888">' + escape(label) + '</small></p>')
        if node.get('title'):
            result.append('<h3 style="font-size:17px;line-height:1.65;font-weight:650;margin:0 0 10px">' +
                          escape(str(node['title'])) + '</h3>')
        result.append('<p style="font-size:17px;line-height:1.8;margin:0 0 10px">' +
                      escape(str(node['text'])).replace('\n', '<br />') + '</p>')
        links = [f'<a href="{escape(s["url"], quote=True)}">{escape(s.get("name") or "原始来源")}</a>'
                 for s in node['sources']]
        result.append('<p style="margin:0"><small style="font-size:12px">' + ' · '.join(links) + '</small></p></li>')
    return ''.join(result) + '</ol></section>'
