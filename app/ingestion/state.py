TRANSITIONS = {
    'QUARANTINED': {'VALIDATING', 'CANCELLED'},
    'VALIDATING': {'EXTRACTING', 'REJECTED', 'FAILED'},
    'EXTRACTING': {'INDEXING', 'NEEDS_REVIEW', 'FAILED'},
    'INDEXING': {'READY', 'FAILED'},
    'NEEDS_REVIEW': {'VALIDATING', 'CANCELLED'},
    'FAILED': {'VALIDATING', 'CANCELLED'},
    'READY': set(), 'REJECTED': set(), 'CANCELLED': set(),
}


def transition(current, target):
    if target not in TRANSITIONS.get(current, set()):
        raise ValueError(f'Invalid transition: {current} -> {target}')
    return target


def result_is_current(lifecycle, current_revision, expected_revision, current_fence, worker_fence):
    return lifecycle == 'ACTIVE' and current_revision == expected_revision and current_fence == worker_fence
