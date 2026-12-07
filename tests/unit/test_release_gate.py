import json,os,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
from scripts.check_local_release import ROOT,inspect,build_report,converter_status

class ReleaseEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=ROOT/'var')
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'evidence.json'

    def test_missing_and_invalid_evidence_fail_closed(self):
        self.assertFalse(inspect(self.path,lambda d:True)['passed'])
        self.path.write_text('invalid',encoding='utf-8')
        self.assertFalse(inspect(self.path,lambda d:True)['passed'])

    def test_failed_or_stale_evidence_never_passes(self):
        self.path.write_text(json.dumps({'passed':False}),encoding='utf-8')
        self.assertFalse(inspect(self.path,lambda d:d['passed'])['passed'])
        self.path.write_text(json.dumps({'passed':True}),encoding='utf-8')
        self.assertTrue(inspect(self.path,lambda d:d['passed'])['passed'])
        os.utime(self.path,(1,1))
        self.assertFalse(inspect(self.path,lambda d:d['passed'])['passed'])

    def test_local_success_does_not_certify_production(self):
        with patch('scripts.check_local_release.inspect',return_value={'passed':True}), patch('scripts.check_local_release.converter_status',return_value={'passed':True}):
            report=build_report()
        self.assertTrue(report['local_checks_passed'])
        self.assertFalse(report['production_ready'])
        self.assertTrue(report['unverified'])

    def test_converter_missing_or_stale_fails(self):
        self.assertFalse(converter_status(self.path)['passed'])
        self.path.touch()
        # Bind-mounted Windows files can be marginally ahead of container time.
        timestamp=time.time()-1
        os.utime(self.path,(timestamp,timestamp))
        self.assertTrue(converter_status(self.path)['passed'])
        os.utime(self.path,(1,1))
        self.assertFalse(converter_status(self.path)['passed'])

    def test_newest_failed_multiuser_run_is_not_hidden_by_old_success(self):
        root=Path(self.temp.name)
        folder=root/'var/verification';folder.mkdir(parents=True)
        old=folder/'multiuser-load.json';old.write_text('{}');os.utime(old,(1,1))
        latest=folder/'multiuser-load-failed.json';latest.write_text('{}')
        with patch('scripts.check_local_release.ROOT',root), patch('scripts.check_local_release.inspect',return_value={'passed':False}) as check:
            report=build_report()
        self.assertEqual(check.call_args_list[0].args[0],latest)
        self.assertFalse(report['gates']['multiuser_load']['passed'])
