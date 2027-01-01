import unittest

from okx_bot import apply_risk_levels, ensure_volume, risk_levels, sell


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

    def test_existing_position_can_be_migrated_to_atr_levels(self):
        position = {"entry": 100, "stop": 98.5, "tp": [101.5, 103, 104.5]}

        self.assertTrue(apply_risk_levels(position, 2))
        self.assertEqual(position["stop"], 97)
        self.assertEqual(position["tp"], [103, 106, 109])


if __name__ == "__main__":
    unittest.main()
