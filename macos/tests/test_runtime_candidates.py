# SPDX-License-Identifier: GPL-3.0-or-later
import unittest
from runtime_candidates import compare


class RuntimeReview(unittest.TestCase):
    old = ('a', {'mesa': {'recipe': 'one'}, 'wine': {'gitlink': '1'}})
    new = ('b', {'mesa': {'recipe': 'two'}, 'wine': {'gitlink': '2'}})

    def check(self, **entries):
        return compare(self.old, self.new, dict(previous='a', candidate='b', decisions=entries))

    def test_changes_are_independent(self):
        adopt = dict(decision='adopt', baseline='10s', candidate='9s',
                     controls='pass', rollback='restore A')
        self.assertEqual(self.check(mesa=adopt)['blocked'], ['wine'])
        self.assertEqual(self.check(mesa=adopt, wine=adopt)['blocked'], [])
        for decision in ('hold', 'reject'):
            self.assertEqual(self.check(mesa={'decision': decision})['blocked'], ['mesa', 'wine'])

    def test_invalid_reviews(self):
        for entries in [dict(mesa=dict(decision='adopt')), dict(wine=dict(decision='yes')),
                        dict(typo={})]:
            with self.assertRaises(ValueError):
                self.check(**entries)
        with self.assertRaises(ValueError):
            compare(self.old, self.new, {'previous': 'b', 'candidate': 'a'})

    def test_patch_only_change_and_removal(self):
        result = compare(('a', {'x': {'patches': {'x.patch': '1'}}, 'y': {}}),
                         ('b', {'x': {'patches': {'x.patch': '2'}}}), {})
        self.assertEqual(result['blocked'], ['x', 'y'])

    def test_unchanged(self):
        self.assertEqual(compare(self.old, self.old, {})['blocked'], [])
