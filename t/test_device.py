import unittest

import device


class DeviceInfoTests(unittest.TestCase):
    def test_uses_detected_android_properties(self):
        info = device.device_info(
            properties={"model": "Example Phone", "android": "14"},
            host="termux-host",
        )
        self.assertEqual(info, {
            "model": "Example Phone",
            "android": "14",
            "host": "termux-host",
        })

    def test_uses_neutral_fallback_when_properties_are_unavailable(self):
        info = device.device_info(properties={}, host="termux-host")
        self.assertEqual(info["model"], "Android device")
        self.assertIsNone(info["android"])
        self.assertEqual(info["host"], "termux-host")

    def test_explicit_configuration_overrides_detected_values(self):
        info = device.device_info(
            config={"device": {"model": "Configured phone", "android": "13"}},
            properties={"model": "Detected phone", "android": "14"},
            host="termux-host",
        )
        self.assertEqual(info["model"], "Configured phone")
        self.assertEqual(info["android"], "13")

    def test_empty_configuration_uses_detection(self):
        info = device.device_info(
            config={"device": {"model": "", "android": ""}},
            properties={"model": "Detected phone", "android": "14"},
        )
        self.assertEqual(info["model"], "Detected phone")
        self.assertEqual(info["android"], "14")


if __name__ == "__main__":
    unittest.main()
