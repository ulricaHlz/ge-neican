"""Structural gates for the scheduled editor; these do not replace reading sources."""

from datetime import datetime
import json
from pathlib import Path
from urllib.parse import urlsplit


def official_host(host):
    policy = json.loads((Path(__file__).resolve().parents[1] / 'registry/news-evidence-policy.json').read_text(encoding='utf-8'))
    if any(host == domain or host.endswith('.' + domain) for domain in policy.get('official_hosts', [])):
        return True
    return (host.endswith(('.gov', '.go.jp', '.gov.uk', '.gov.il', '.gov.au', '.gov.cn', '.gov.za',
                           '.govt.nz', '.gov.qa', '.gc.ca', '.gouv.fr', '.europa.eu'))
            or host == 'baochinhphu.vn' or host.endswith('.baochinhphu.vn'))


def attributed_report_errors(item):
    """Allow a scoped, visibly attributed report; never promote it to confirmation."""
    review = item.get('editorial_review') or {}
    if review.get('claim_status') != 'attributed_report':
        return ['attributed report required']
    policy = json.loads((Path(__file__).resolve().parents[1] / 'registry/news-evidence-policy.json').read_text(encoding='utf-8'))
    errors = []
    if review.get('claim_type') == 'military_statement':
        if item.get('independently_verified') is not False or not str(item.get('uncertainty') or '').strip():
            errors.append('military statement must explicitly remain unconfirmed with public uncertainty')
    if item.get('verification') != 'B' or review.get('claim_type') not in policy['attributed_report_types']:
        errors.append('attributed report requires B evidence and an eligible claim type')
    attribution = str(review.get('attribution') or '').strip()
    if len(attribution) < 3 or not any(attribution in str(item.get(k) or '') for k in ('title', 'facts')):
        errors.append('source attribution must appear in public title or facts')
    source_urls = {s.get('url') for s in item.get('sources', [])}
    trusted = False
    for check in review.get('source_checks', []):
        if not isinstance(check, dict):
            continue
        parsed = urlsplit(check.get('url') or '')
        host = parsed.hostname or ''
        outlet = any(host == domain or host.endswith('.' + domain) for domain in policy['newsroom_hosts'])
        research = (review.get('claim_type') == 'research_report' and check.get('source_kind') == 'research'
                    and any(host == domain or host.endswith('.' + domain)
                            for domain in policy.get('research_hosts', [])))
        valid_page = (parsed.scheme == 'https' and parsed.path not in ('', '/')
                      and check.get('url') in source_urls and check.get('read_status') == 'read'
                      and check.get('supports_claim') is True and bool(check.get('original_origin')))
        trusted |= valid_page and ((outlet and check.get('source_kind') == 'news_media')
                                 or (official_host(host) and check.get('source_kind') == 'official') or research)
    if not trusted:
        errors.append('attributed report requires an actually-read registered newsroom, research report or official document')
    return errors


def validate_automated_review(bundle, item):
    if bundle.get('editor_mode') != 'automated':
        return []
    review = item.get('editorial_review')
    if not isinstance(review, dict):
        return ['automated editorial_review required']
    errors = []
    if not review.get('value_rationale'):
        errors.append('news value rationale required')
    if review.get('material_uncertainty') is not False:
        errors.append('unresolved material uncertainty prevents automatic publication')
    checks = review.get('source_checks')
    attributed = review.get('claim_status') == 'attributed_report'
    if not isinstance(checks, list) or len(checks) < (1 if attributed else 2):
        return errors + ['at least one actually-read source check required' if attributed else
                         'at least two actually-read source checks required']
    source_urls = {s.get('url') for s in item.get('sources', [])}
    origins, official = set(), False
    for check in checks:
        if not isinstance(check, dict):
            errors.append('source check must be an object')
            continue
        if check.get('url') not in source_urls or check.get('read_status') != 'read' or check.get('supports_claim') is not True:
            errors.append('failed or unsupported source read')
        try:
            read_at = datetime.fromisoformat(check['read_at'].replace('Z', '+00:00'))
            reviewed_at = datetime.fromisoformat(bundle['reviewed_at'].replace('Z', '+00:00'))
            if read_at.tzinfo is None or read_at > reviewed_at:
                raise ValueError()
        except (KeyError, ValueError, TypeError):
            errors.append('actual source read timestamp required')
        origin = str(check.get('original_origin') or '').strip().casefold()
        if origin:
            origins.add(origin)
        else:
            errors.append('original information origin required')
        host = urlsplit(check.get('url') or '').hostname or ''
        government_host = official_host(host)
        if check.get('source_kind') == 'official' and government_host and check.get('read_status') == 'read':
            official = True
    if review.get('claim_status') == 'confirmed':
        if len(origins) < 2:
            errors.append('same-origin reporting is not independent confirmation')
    elif review.get('claim_status') == 'official_announcement':
        if not official or review.get('claim_type') not in {'policy_announcement', 'diplomatic_statement', 'signed_document'}:
            errors.append('announcement exception requires a read official document and eligible claim type')
    elif attributed:
        errors.extend(attributed_report_errors(item))
    else:
        errors.append('unconfirmed claims cannot automatically publish')
    return errors
