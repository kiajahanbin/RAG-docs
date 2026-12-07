import unittest
from dataclasses import replace
from app.authorization.policy import DOCUMENT_ACTIONS, PolicyContext, decide


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.base = PolicyContext(True, True, DOCUMENT_ACTIONS, True, frozenset(), frozenset(), 2, 1)

    def test_owner_still_requires_role(self):
        self.assertTrue(decide(self.base, 'document.read'))
        self.assertFalse(decide(replace(self.base, capabilities=frozenset()), 'document.read'))

    def test_admin_is_not_content_permission(self):
        self.assertFalse(decide(replace(self.base, owner=False), 'document.read'))

    def test_deny_overrides_owner_and_independent_allow(self):
        context = replace(self.base, allows=frozenset({'document.read'}), denies=frozenset({'document.read'}))
        self.assertFalse(decide(context, 'document.read'))

    def test_query_requires_metadata_and_evidence(self):
        context = replace(self.base, owner=False, allows=frozenset({'document.query'}))
        self.assertFalse(decide(context, 'document.query'))
        context = replace(context, allows=frozenset({'document.query', 'document.view_metadata', 'document.view_evidence'}))
        self.assertTrue(decide(context, 'document.query'))
        self.assertFalse(decide(context, 'document.read'))
        self.assertFalse(decide(context, 'document.download'))

    def test_suspension_tenant_and_classification_are_hard_boundaries(self):
        for changes in ({'active': False}, {'same_tenant': False}, {'clearance': 0}):
            self.assertFalse(decide(replace(self.base, **changes), 'document.read'))

    def test_trash_only_permits_restore(self):
        context = replace(self.base, lifecycle='TRASHED')
        self.assertFalse(decide(context, 'document.query'))
        self.assertFalse(decide(context, 'document.download'))
        self.assertTrue(decide(context, 'document.restore'))
        self.assertFalse(decide(replace(context, lifecycle='PURGED'), 'document.restore'))

    def test_unknown_actions_fail_closed(self):
        self.assertFalse(decide(self.base, 'document.execute'))
