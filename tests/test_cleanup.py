import os
from pathlib import Path
import tempfile
import time
import unittest

from monitor.cleanup import CleanupInventory


class CleanupTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.inventory=CleanupInventory(self.root)

    def file(self,name,old=True):
        path=self.root/name
        path.write_text('fixture',encoding='utf-8')
        if old:
            os.utime(path,(time.time()-9*86400,)*2)
        return path

    def test_only_old_temp_files(self):
        self.file('old.tmp'); self.file('new.tmp',False); self.file('document.docx')
        result=self.inventory.scan()
        self.assertEqual(len(result['files']),1)
        self.assertTrue(result['files'][0]['path'].endswith('old.tmp'))

    def test_changed_file_is_preserved(self):
        path=self.file('old.tmp')
        key=self.inventory.scan()['files'][0]['id']
        path.write_text('changed contents',encoding='utf-8')
        result=self.inventory.delete([key])
        self.assertFalse(result['results'][0]['ok'])
        self.assertTrue(path.exists())

    def test_delete_exact_fixture(self):
        path=self.file('old.tmp')
        key=self.inventory.scan()['files'][0]['id']
        result=self.inventory.delete([key,key])
        self.assertEqual(len(result['results']),1)
        self.assertTrue(result['results'][0]['ok'],result)
        self.assertFalse(path.exists())
        self.assertEqual(result['deleted_bytes'],7)

    def test_arbitrary_path_rejected(self):
        self.assertFalse(self.inventory.delete(['C:/anything'])['results'][0]['ok'])

    def test_junction_excluded(self):
        from unittest.mock import patch
        self.file('old.tmp')
        with patch('monitor.cleanup.is_link',return_value=True):
            self.assertEqual(self.inventory.scan()['files'],[])
