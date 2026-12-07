"""Structural gates for the scheduled editor; these do not replace reading sources."""

from datetime import datetime
from urllib.parse import urlsplit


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
    if not isinstance(checks, list) or len(checks) < 2:
        return errors + ['at least two actually-read source checks required']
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
        government_host = (host.endswith(('.gov', '.go.jp', '.gov.uk', '.gov.il', '.gov.au', '.gov.cn', '.gov.za', '.govt.nz', '.gouv.fr', '.europa.eu'))
                           or host == 'baochinhphu.vn' or host.endswith('.baochinhphu.vn'))
        if check.get('source_kind') == 'official' and government_host and check.get('read_status') == 'read':
            official = True
    if review.get('claim_status') == 'confirmed':
        if len(origins) < 2:
            errors.append('same-origin reporting is not independent confirmation')
    elif review.get('claim_status') == 'official_announcement':
        if not official or review.get('claim_type') not in {'policy_announcement', 'diplomatic_statement', 'signed_document'}:
            errors.append('announcement exception requires a read official document and eligible claim type')
    else:
        errors.append('unconfirmed claims cannot automatically publish')
    return errors
