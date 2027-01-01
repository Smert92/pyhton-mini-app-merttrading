import unittest

from okx_bot import (
    apply_risk_levels,
    allocation_percent,
    ensure_volume,
    manage_position,
    position_limit,
    position_units,
    risk_levels,
    sell,
)


class WalletVolumeTests(unittest.TestCase):
    def test_legacy_wallet_seeds_volume_from_open_positions(self):
        wallet = {
            "pos": {
                "BTC-USDT": {"entry": 10, "units": 2, "units0": 3},
            },
        }

        ensure_volume(wallet)

        self.assertEqual(wallet["vol"], 30)

    def test_sell_adds_executed_notional_to_volume(self):
        wallet = {
            "bal": 1000,
            "vol": 20,
            "pos": {
                "BTC-USDT": {"entry": 10, "units": 2, "units0": 2, "pnl": 0},
            },
            "n": 0,
            "w": 0,
            "history": [],
        }

        sell(wallet, "BTC-USDT", 11, 1, "TP1")

        self.assertEqual(wallet["vol"], 31)

    def test_existing_volume_is_not_recounted(self):
        wallet = {"vol": 120, "pos": {"BTC-USDT": {"entry": 10, "units": 2}}}

        ensure_volume(wallet)

        self.assertEqual(wallet["vol"], 120)

    def test_stop_and_targets_are_based_on_entry_atr(self):
        stop_distance, targets = risk_levels(100, 2)

        self.assertEqual(stop_distance, 3)
        self.assertEqual(targets, [103, 106, 109])

    def test_wallet_allocation_defaults_to_four_equal_positions(self):
        allocation = allocation_percent(25)

        self.assertEqual(position_limit(allocation), 4)
        self.assertEqual(position_units(1000, allocation, 10) * 10, 250)

    def test_allocation_is_clamped_and_invalid_values_use_default(self):
        self.assertEqual(allocation_percent(0), 5)
        self.assertEqual(allocation_percent(110), 100)
        self.assertEqual(allocation_percent("invalid"), 25)
        self.assertEqual(allocation_percent(float("nan")), 25)

    def test_existing_position_can_be_migrated_to_atr_levels(self):
        position = {"entry": 100, "stop": 98.5, "tp": [101.5, 103, 104.5]}

        self.assertTrue(apply_risk_levels(position, 2))
        self.assertEqual(position["stop"], 97)
        self.assertEqual(position["tp"], [103, 106, 109])

    def test_stop_triggers_when_intrabar_low_touches_stop(self):
        wallet = self.wallet_with_position()

        manage_position(wallet, "BTC-USDT", 99, 96, 100, None)

        self.assertNotIn("BTC-USDT", wallet["pos"])
        self.assertIn("SAT BTC-USDT stop @97 ", wallet["history"][-1])

    def test_target_triggers_when_intrabar_high_touches_target(self):
        wallet = self.wallet_with_position()

        manage_position(wallet, "BTC-USDT", 102, 99, 103, None)

        position = wallet["pos"]["BTC-USDT"]
        self.assertEqual(position["hit"], 1)
        self.assertAlmostEqual(position["units"], 6.7)
        self.assertIn("SAT BTC-USDT TP1 @103", wallet["history"][-1])

    def test_stop_wins_if_same_candle_touches_stop_and_target(self):
        wallet = self.wallet_with_position()

        manage_position(wallet, "BTC-USDT", 100, 96, 110, None)

        self.assertNotIn("BTC-USDT", wallet["pos"])
        self.assertIn("SAT BTC-USDT stop @97 ", wallet["history"][-1])

    @staticmethod
    def wallet_with_position():
        return {
            "bal": 1000,
            "vol": 0,
            "n": 0,
            "w": 0,
            "history": [],
            "pos": {
                "BTC-USDT": {
                    "entry": 100,
                    "units": 10,
                    "units0": 10,
                    "stop": 97,
                    "tp": [103, 106, 109],
                    "hit": 0,
                    "pnl": 0,
                },
            },
        }


if __name__ == "__main__":
    unittest.main()
