"""Reader-safe static presentation of the website's existing content fields."""

from html import escape
import math


def text(value):
    return escape(str(value)).replace('\n', '<br />')


def paragraphs(value, label=''):
    result = []
    for item in value if isinstance(value, list) else [value]:
        title = item.get('title', label) if isinstance(item, dict) else label
        content = item.get('text', '') if isinstance(item, dict) else item
        if content:
            result.append('<p>' + ('<strong>' + text(title) + '：</strong>' if title else '') +
                          text(content) + '</p>')
    return ''.join(result)


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def bar(percent):
    return ('<div aria-hidden="true" style="height:10px;background:#ddd;border-radius:4px;margin:6px 0 14px">'
            '<div style="height:10px;background:#6488ac;border-radius:4px;width:' +
            f'{max(0, min(100, percent)):.2f}' + '%"></div></div>')


def card(content):
    return '<div style="border:1px solid #888;border-radius:10px;padding:14px;margin:18px 0">' + content + '</div>'


def heading(value):
    return '<h4 style="font-size:17px;line-height:1.6;margin:0 0 10px">' + text(value) + '</h4>' if value else ''


def render_supplements(event):
    """No scripts, external assets or inferred numbers; text survives CSS removal."""
    result = []
    for key, label in [('concepts', '概念解释'), ('background', '背景与现有格局')]:
        result.append(paragraphs(event.get(key, ''), label))
    metrics = event.get('metrics')
    if isinstance(metrics, list) and metrics:
        entries = [m for m in metrics if isinstance(m, dict)]
        cells = []
        for index in range(0, len(entries), 2):
            row = []
            for metric in entries[index:index + 2]:
                row.append('<td style="width:50%;vertical-align:top;padding:8px 10px;text-align:left">'
                           '<small style="display:block;font-size:13px;line-height:1.6;color:#888">' +
                           text(metric.get('label', '')) + '</small><br />'
                           '<strong style="font-size:21px;line-height:1.5">' +
                           text(metric.get('value', '')) + '</strong></td>')
            cells.append('<tr>' + ''.join(row) + '</tr>')
        result.append(card('<table role="presentation" style="width:100%;border-collapse:collapse;'
                           'table-layout:fixed"><tbody>' + ''.join(cells) + '</tbody></table>'))
    for visual in event.get('visuals', []) or []:
        if not isinstance(visual, dict):
            continue
        body = heading(visual.get('title'))
        kind = visual.get('type')
        if kind == 'progress':
            value, total = visual.get('value'), visual.get('total')
            if not (number(value) and number(total) and total > 0):
                continue
            percent = max(0, min(100, value / total * 100))
            body += '<p><strong>' + f'{percent:.1f}%' + '</strong><br />' + text(
                f'{value} / {total} {visual.get("unit", "")}') + '</p>' + bar(percent)
        elif kind == 'comparison':
            for column in visual.get('columns', []):
                body += heading(column.get('title')) + '<ul>' + ''.join(
                    '<li>' + text(item) + '</li>' for item in column.get('items', [])) + '</ul>'
        elif kind == 'flow':
            body += '<ol>' + ''.join('<li>' + text(step) + '</li>' for step in visual.get('steps', [])) + '</ol>'
        elif kind == 'list':
            body += '<ul>' + ''.join('<li>' + text(item) + '</li>' for item in visual.get('items', [])) + '</ul>'
        else:
            continue
        if visual.get('note'):
            body += '<p><small>' + text(visual['note']) + '</small></p>'
        result.append(card(body))
    for chart in event.get('charts', []) or []:
        if not isinstance(chart, dict):
            continue
        rows = [r for r in chart.get('data', []) if isinstance(r, dict) and
                number(r.get('value')) and r['value'] >= 0]
        if not rows:
            continue
        maximum = max(1, *(r['value'] for r in rows))
        body = heading(chart.get('title') or '数据变化')
        for row in rows:
            body += '<p>' + text(row.get('label', '')) + ' · <strong>' + text(
                f'{row["value"]} {chart.get("unit", "")}') + '</strong></p>' + bar(row['value'] / maximum * 100)
        if chart.get('note'):
            body += '<p><small>' + text(chart['note']) + '</small></p>'
        result.append(card(body))
    return ''.join(result)
