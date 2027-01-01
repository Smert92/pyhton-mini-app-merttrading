import unittest

from okx_bot import ensure_volume, sell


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


if __name__ == "__main__":
    unittest.main()
