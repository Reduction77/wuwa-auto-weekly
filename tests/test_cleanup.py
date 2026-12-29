import os
from pathlib import Path
import stat
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from garden import cleanup
from garden.cleanup_ui import CleanupPage


RUN = 'evidence/garden-run-1798456551375939700'


class CleanupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)/'data'
        self.data.mkdir()

    def write(self, name, days=0):
        file = self.data/name
        file.parent.mkdir(parents=True,exist_ok=True)
        file.write_bytes(b'test')
        stamp = time.time()-days*86400
        os.utime(file,(stamp,stamp))
        return file

    def test_fresh_install_needs_no_evidence_directory(self):
        self.assertEqual(cleanup.scan(self.data),([],0))

    def test_only_explicit_diagnostic_paths_can_be_removed(self):
        keep = [self.write(name) for name in [
            'profile.json','history.db','history.db-wal','accounts.json',
            'evidence/readme.txt','evidence/other/0001.png',RUN+'/keep.json',
            RUN+'/notes.png','diagnostics/20261117-165053/notes.json',
            'evidence/garden-run-mine/0001.png','../garden/assets/stage-advance.png']]
        examples = [RUN+'/0001.png',RUN+'/0001.json',RUN+'/actions.jsonl',
                    'evidence/1798457011560084800.png','evidence/account-switch.jsonl',
                    'evidence/return-login-actions.jsonl','evidence/weekly-status.json',
                    'diagnostics/20261117-165053/result.json',
                    'evidence/garden-entry-1794909836751823600/before.png']
        removed = [self.write(name) for name in examples]
        items,skipped = cleanup.scan(self.data)
        self.assertEqual(skipped,0)
        self.assertEqual({i.path.as_posix() for i in items},set(examples))
        self.assertEqual(cleanup.remove_files(self.data,items),(9,36,0))
        self.assertTrue(all(p.read_bytes()==b'test' for p in keep))
        self.assertFalse(any(p.exists() for p in removed))
        self.assertFalse(removed[-1].parent.exists())

    def test_filter_by_modified_time_and_group(self):
        old = self.write(RUN+'/0001.png',10)
        recent = self.write(RUN+'/0002.png',2)
        log = self.write(RUN+'/actions.jsonl',35)
        items,_ = cleanup.scan(self.data)
        now = time.time()
        self.assertEqual(sum(i.older_than(30,now) for i in items),1)
        self.assertEqual(sum(i.older_than(0,now) for i in items),3)
        chosen = [i for i in items if i.older_than(7,now) and i.group=='samples']
        self.assertEqual(cleanup.remove_files(self.data,chosen),(1,4,0))
        self.assertFalse(old.exists())
        self.assertTrue(recent.exists() and log.exists())

    def test_changed_missing_and_new_files_are_untouched(self):
        changed = self.write(RUN+'/0001.png')
        missing = self.write(RUN+'/0002.png')
        items,_ = cleanup.scan(self.data)
        changed.write_bytes(b'changed')
        missing.unlink()
        new = self.write(RUN+'/0003.png')
        self.assertEqual(cleanup.remove_files(self.data,items),(0,0,2))
        self.assertTrue(changed.exists() and new.exists())

    def test_unlink_failure_is_counted_and_other_files_continue(self):
        self.write(RUN+'/0001.png')
        self.write(RUN+'/0002.png')
        items,_ = cleanup.scan(self.data)
        unlink = Path.unlink
        def locked(path):
            if path.name == '0001.png':
                raise PermissionError()
            unlink(path)
        with patch.object(Path,'unlink',locked):
            self.assertEqual(cleanup.remove_files(self.data,items),(1,4,1))

    def test_junction_added_after_scan_blocks_deletion(self):
        file = self.write(RUN+'/0001.png')
        items,_ = cleanup.scan(self.data)
        lstat = Path.lstat
        def junction(path):
            if path == file.parent:
                return SimpleNamespace(st_mode=stat.S_IFDIR,
                    st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
            return lstat(path)
        with patch.object(Path,'lstat',junction):
            self.assertEqual(cleanup.scan(self.data),([],1))
            self.assertEqual(cleanup.remove_files(self.data,items),(0,0,1))
        self.assertTrue(file.exists())

    def test_cannot_delete_outside_preview_scope(self):
        file = self.write('../other.png')
        entry = cleanup.File(Path('../other.png'),'samples',4,0,(0,0))
        self.assertEqual(cleanup.remove_files(self.data,[entry]),(0,0,1))
        self.assertTrue(file.exists())

    def test_user_must_confirm_and_cannot_clean_during_game_task(self):
        file = self.write(RUN+'/0001.png')
        page = CleanupPage.__new__(CleanupPage)
        page.app = SimpleNamespace(busy=True)
        page.selected,_ = cleanup.scan(self.data)
        page.days = Mock()
        page.days.get.return_value = 0
        page.scan = Mock()
        with patch('garden.cleanup_ui.messagebox.askyesno',side_effect=[False,True]) as ask:
            page.confirm()
            ask.assert_not_called()
            page.app.busy = False
            page.confirm()
            page.scan.assert_not_called()
            self.assertTrue(file.exists())
            page.confirm()
            page.scan.assert_called_once_with(tuple(page.selected))
