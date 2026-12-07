"""File provenance is not a legal edition or effective-date certification."""
import re
VERSION_POLICY = (
    'Keep every rule tied to its supplied document and file version. '
    'file_version_number is an upload revision, NOT a statute amendment year. '
    'file_sha256 identifies the exact file; it does not certify legal authority. '
    'Legal edition and effective dates are unverified unless explicitly supported by cited text. '
    'Never silently merge original and amended provisions or assume a later upload is legally newer. '
    'When provisions differ, name each source separately, retain its scope and exceptions, '
    'and do not assert repeal or current applicability without supporting evidence. '
    'Locator page numbers refer only to that supplied file; do not transfer them to another PDF. '
    'A file the user mentions but which is absent from evidence has not been inspected. '
    'Do not fill gaps using model memory or laws outside the supplied evidence. '
    'Provenance keys are internal metadata, not answer text. Never print their field names or boolean values. '
    'The interface already presents file version, source coverage and OCR warnings. '
    'Mention an unverified legal edition or missing effective date only if it materially affects the asked question; '
    'do not append a generic legal-validity or upload-version disclaimer to summaries or comparisons. '
    'For summaries target 120-180 Persian words and stay below 220; for comparisons stay below 350 unless the user explicitly requests detail. '
    'Prioritize requested facts, conditions and exceptions over introductory and closing caveats. '
    'Do not repeat the same condition as both a rule and a separate inference.'
    ' Internal metadata keys and identifiers must never appear in answer or claim fields. '
    'Use the document title and readable source_location when available; if no location is supplied, '
    'do not invent one or print a locator. Put evidence IDs only in citations/evidence_id fields.'
)


def source_location(locator):
    """Only expose meaningful page numbers, not storage/evaluation identifiers."""
    match=re.fullmatch(r'page:([1-9][0-9]*)',locator or '')
    return 'صفحهٔ '+match.group(1) if match else ''


def validate_visible_metadata(answer, chunks):
    """Reject leaked generated metadata, preserving legitimate technical sources."""
    from .response_validation import InvalidAnswer
    sources='\n'.join(c.text for c in chunks)
    values={'file_version_id','file_sha256','legal_edition_verified','numeric_accuracy_unverified',
            'page_reference_basis','numeric_source_conflicts'}
    for chunk in chunks:
        values.update((str(chunk.pk),str(chunk.version_id),str(chunk.version.document_id),chunk.version.sha256))
        if chunk.locator and not source_location(chunk.locator):
            values.add(chunk.locator)
    for value in values:
        if value and value in answer and value not in sources:
            raise InvalidAnswer('OUTPUT_INTERNAL_METADATA')

def file_provenance(version):
    return {'file_version_id':str(version.pk), 'file_version_number':version.number,
            'file_sha256':version.sha256, 'legal_edition_verified':False,
            'page_reference_basis':'supplied_file_only'}

def evidence_identity(item):
    return (item.get('document_id', item.get('document')), item.get('file_version_id'))
