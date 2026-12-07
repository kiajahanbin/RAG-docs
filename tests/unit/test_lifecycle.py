import unittest
from app.ingestion.state import result_is_current, transition


class LifecycleTests(unittest.TestCase):
    def test_only_defined_state_transitions(self):
        self.assertEqual(transition('QUARANTINED', 'VALIDATING'), 'VALIDATING')
        with self.assertRaises(ValueError):
            transition('QUARANTINED', 'READY')

    def test_delete_and_restore_do_not_accept_late_worker(self):
        self.assertTrue(result_is_current('ACTIVE', 1, 1, 'a', 'a'))
        self.assertFalse(result_is_current('TRASHED', 2, 1, 'a', 'a'))
        self.assertFalse(result_is_current('ACTIVE', 3, 1, 'a', 'a'))

    def test_stale_worker_fence_fails(self):
        self.assertFalse(result_is_current('ACTIVE', 1, 1, 'new', 'old'))
