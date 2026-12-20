import unittest

from asli.lambda_handler import handler
from asli.local import fixture_index, handler as local_handler


class LambdaAdapter(unittest.TestCase):
    def test_the_lambda_entry_point_returns_the_local_verdict_unchanged(self):
        url = sorted(fixture_index())[0]
        event = {"url": url}
        self.assertEqual(handler(event), local_handler(event))

    def test_a_second_argument_is_ignored_so_sam_can_pass_context(self):
        url = sorted(fixture_index())[0]
        self.assertEqual(handler({"url": url}, object()), local_handler({"url": url}))
