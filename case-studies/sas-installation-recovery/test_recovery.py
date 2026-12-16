import unittest

from verify_checksum import MANIFEST, SOURCE, matches, propose


class RecoveryTests(unittest.TestCase):
    def test_candidate(self):
        self.assertTrue(matches(propose(SOURCE), MANIFEST))

    def test_same_size_wrong_locale(self):
        self.assertEqual(len(SOURCE), len(propose(SOURCE)))
        self.assertFalse(matches(SOURCE, MANIFEST))

    def test_wrong_size_even_with_correct_digest(self):
        self.assertFalse(matches(propose(SOURCE), MANIFEST.replace(b'20', b'21')))

    def test_byte_changes(self):
        data = propose(SOURCE)
        for changed in (data.rstrip(), data.replace(b'\n', b'\r\n'), b'\xef\xbb\xbf' + data):
            with self.subTest(changed=changed):
                self.assertFalse(matches(changed, MANIFEST))

    def test_missing_or_duplicate_entry(self):
        for manifest in (b'<files/>', b'<root>' + MANIFEST * 2 + b'</root>'):
            with self.assertRaises(ValueError):
                matches(SOURCE, manifest)

    def test_ambiguous_source(self):
        for source in (b'<demo/>', SOURCE * 2):
            with self.assertRaises(ValueError):
                propose(source)
