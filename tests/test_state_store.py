"""Unit tests for JSON state & SFO cache persistence."""

import os
import tempfile
import unittest

from ps3_center.core.state_store import StateStore


class TestStateStore(unittest.TestCase):
    def test_save_and_load_state_and_sfo(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_path = os.path.join(tmp, "state.json")
            sfo_path = os.path.join(tmp, "sfo.json")
            store = StateStore(state_file=state_path, sfo_cache_file=sfo_path)

            payload = {"config": {"ip": "192.168.1.50"}, "queue_order": ["u1"], "items": {"u1": {"stage": "pendiente"}}}
            store.save_state(payload)
            self.assertEqual(store.load_state(), payload)

            sfo = {"BCUS98111": {"title": "God of War III", "app_ver": "1.03"}}
            store.save_sfo_cache(sfo)
            self.assertEqual(store.load_sfo_cache(), sfo)

            store.clear_sfo_cache()
            self.assertEqual(store.load_sfo_cache(), {})


if __name__ == "__main__":
    unittest.main()
