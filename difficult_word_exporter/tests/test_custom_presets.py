from __future__ import annotations

import unittest

from difficult_word_exporter.custom_presets import (
    custom_presets,
    delete_custom_preset,
    is_custom_preset_key,
    save_custom_preset,
    settings_for_custom_preset,
)


class CustomPresetTests(unittest.TestCase):
    def test_save_update_delete_custom_preset(self) -> None:
        config = {}
        key = save_custom_preset(config, "My Preset", {"result_limit": 25})
        self.assertTrue(is_custom_preset_key(key))
        self.assertEqual(settings_for_custom_preset(config, key)["result_limit"], 25)

        save_custom_preset(config, "My Preset", {"result_limit": 50}, key=key)
        self.assertEqual(settings_for_custom_preset(config, key)["result_limit"], 50)

        self.assertTrue(delete_custom_preset(config, key))
        self.assertEqual(custom_presets(config), {})


if __name__ == "__main__":
    unittest.main()
