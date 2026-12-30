"""(C) Copyright 2026, by Ross Richardson

Offline Git fixtures for the post-port model source check.
@author ross richardson
"""
from pathlib import Path
import subprocess
import tempfile
import unittest

from deploy import check_model_sources as check


class SourceReviewTests(unittest.TestCase):
    def git(self, *args):
        return subprocess.check_output(
            ['git', '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
             '-c', 'core.hooksPath=/dev/null', '-c', 'commit.gpgsign=false', *args],
            cwd=self.repo, text=True).strip()

    def commit(self):
        self.git('add', '.')
        self.git('commit', '-qm', 'Fixture')
        return self.git('rev-parse', 'HEAD')

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name)
        self.git('init', '-q')
        self.source = self.repo/'src/main/java/Model.java'
        self.source.parent.mkdir(parents=True)
        self.source.write_text('txn.commit();')
        (self.repo/'pom.xml').write_text('<project/>')
        self.release = self.commit()
        self.source.write_text('txn.commit(); // web resource cleanup')
        (self.source.parent/'Web.java').write_text('class Web {}')
        port = self.commit()
        self.review = self.repo/check.REVIEW
        self.review.parent.mkdir()
        rows = ['release\t'+self.release]
        for path, pair in check.delta(self.repo, self.release, port).items():
            rows.append('\t'.join([path, *pair, 'Web lifecycle support']))
        self.review.write_text('\n'.join(rows)+'\n')
        self.candidate = self.commit()

    def test_exact_pair_and_unrelated_changes(self):
        (self.repo/'notes.md').write_text('Release draft')
        result = check.check(self.repo, self.release, self.candidate)
        self.assertEqual(result['reviewed_differences'], 2)
        with self.assertRaisesRegex(ValueError, 'requested'):
            check.check(self.repo, self.candidate)
        with self.assertRaisesRegex(ValueError, 'checkout changed'):
            check.check(self.repo, candidate=self.release)

    def test_rollback_in_already_adapted_file(self):
        self.source.write_text('txn.rollback(); // web resource cleanup')
        self.commit()
        with self.assertRaisesRegex(ValueError, 'Model.java'):
            check.check(self.repo)

    def test_removing_adaptation_requires_removing_stale_entry(self):
        self.source.write_text('txn.commit();')
        self.commit()
        with self.assertRaisesRegex(ValueError, 'Model.java'):
            check.check(self.repo)

    def test_deletion_addition_and_build_change(self):
        self.source.unlink()
        (self.repo/'src/main/resources').mkdir()
        (self.repo/'src/main/resources/persistence.xml').write_text('new')
        (self.repo/'pom.xml').write_text('changed')
        self.commit()
        with self.assertRaises(ValueError) as failure:
            check.check(self.repo)
        for name in ('Model.java', 'persistence.xml', 'pom.xml'):
            self.assertIn(name, str(failure.exception))

    def test_dirty_staged_ignored_and_hidden_changes(self):
        self.source.write_text('edited')
        with self.assertRaisesRegex(ValueError, 'Uncommitted'):
            check.check(self.repo)
        self.git('add', '.')
        with self.assertRaisesRegex(ValueError, 'Uncommitted'):
            check.check(self.repo)
        self.git('restore', '--staged', '--worktree', '.')
        (self.repo/'.gitignore').write_text('Extra.java\n')
        extra = self.source.parent/'Extra.java'
        extra.write_text('local')
        with self.assertRaisesRegex(ValueError, 'Extra.java'):
            check.check(self.repo)
        extra.unlink()
        self.git('update-index', '--skip-worktree', 'src/main/java/Model.java')
        with self.assertRaisesRegex(ValueError, 'hidden'):
            check.check(self.repo)

    def test_cannot_use_uncommitted_duplicate_or_unexplained_review(self):
        row = self.review.read_text().splitlines()[-1]
        original = self.review.read_text()
        self.review.write_text(original + row + '\n')
        with self.assertRaisesRegex(ValueError, 'Uncommitted'):
            check.check(self.repo)
        self.commit()
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            check.check(self.repo)
        self.review.write_text(original.replace('Web lifecycle support', ' '))
        self.commit()
        with self.assertRaisesRegex(ValueError, 'Invalid'):
            check.check(self.repo)

    def test_unavailable_release_and_special_files(self):
        with self.assertRaises(ValueError):
            check.delta(self.repo, '0'*40, self.candidate)
        self.source.unlink()
        self.source.symlink_to('Web.java')
        self.commit()
        with self.assertRaisesRegex(ValueError, 'mode'):
            check.check(self.repo)


if __name__ == '__main__':
    unittest.main()
