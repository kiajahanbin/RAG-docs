"""Bounded, deterministic evidence-reference traversal, not an LLM agent.

Only explicit local article references are followed. No external calls or tools.
"""
import re
from app.authorization.services import can, membership
from app.core.models import Chunk
from .text import normalize

REFERENCE = re.compile(r'(?:طبق|مطابق|موضوع|به استناد) ماده\s+(\d{1,4})(?!\d)(?!\s*مکرر)')


def expand_references(user, organization_id, seeds, limit=8):
    slots = min(4, max(0, limit - len(seeds)))
    if limit < 2 or not seeds or not slots:
        return seeds[:limit]
    membership(user, organization_id)
    # Follow high-ranked roots, but never remove initial evidence.
    roots = seeds[:max(1, limit // 2)]
    additions = []
    seen = {str(c.pk) for c in seeds}
    visited = set()
    frontier = roots
    lookups = 0
    chars = 0
    for _ in range(2):
        following = []
        for source in frontier:
            doc = source.version.document
            if (str(doc.organization_id) != str(organization_id) or
                    doc.current_version_id != source.version_id or doc.processing != 'READY' or
                    doc.publication == 'ARCHIVED' or not can(user, doc, 'document.query') or
                    source.version.extraction_stats.get('numeric_accuracy_unverified')):
                continue
            for number in REFERENCE.findall(normalize(source.text)):
                key = (str(source.version_id), number)
                if key in visited:
                    continue
                visited.add(key)
                if lookups >= 6 or len(additions) >= slots:
                    break
                lookups += 1
                # A heading at the start is required; mentions in prose do not qualify.
                pattern = r'^ماده ' + number + r'([ .:ـ–-]|$)'
                candidates = list(Chunk.objects.filter(version_id=source.version_id,
                    normalized__regex=pattern).select_related('version__document').order_by('ordinal')[:2])
                if len(candidates) != 1:
                    continue  # Missing or ambiguous target: never guess.
                target = candidates[0]
                heading = normalize(target.text)
                if re.match(r'^ماده ' + number + r'\s*مکرر', heading):
                    continue
                if str(target.pk) in seen or len(target.text) > 8000 or chars + len(target.text) > 12000:
                    continue
                if not can(user, target.version.document, 'document.query'):
                    continue
                seen.add(str(target.pk)); chars += len(target.text)
                additions.append(target); following.append(target)
        if not following:
            break
        frontier = following
    return seeds[:limit] + additions
