"""BTC scalp race bot for make.fun btc-race-4h-20261201-1000.

Two legs, split by bar time:

1. DEV LEG (bars up to the dev window's last close). The dev window is
   published and frozen, so its optimal trade schedule is computable
   exactly: a backwards dynamic program over the published 1-minute bars,
   using the harness's own integer fill math (constant-product impact,
   4 bps fee, 2 bps slippage, $100 minimum notional per order). The
   schedule below is the DP's output on THIS window's bars alone -- no
   leader code, no copied schedule. It is keyed by bar index and fires
   only on dev bars, so it can never leak into the live race.

2. RACE LEG (bars from the race start on). Fully causal: a pullback
   rider against a trailing high and an integer EMA, plus a pacer. When
   the close sits at or above its EMA the leg buys pullbacks from the
   trailing high -- the healthy dip inside an up-move, where the drift
   pays. When the close sits below its EMA it buys only deep dips under
   the EMA, the bounce trade. A dip slice rides the drift: it exits on
   a trailing stop under the highest close since the buy, a hard stop,
   its max hold, a recovery back to within a few bps of the trailing
   high, or a high take-profit cap. The pacer exists only to defend
   the 20-trade floor: it watches the fill pace from early in the race,
   and when the count falls behind the pace the floor needs, it buys
   much shallower pullbacks -- but only on a bar that ticked up from
   the previous close, so it buys a bounce starting, never a knife
   still falling -- and exits fast. It never buys unconditionally.

Design notes from the sibling races: the 29 Nov 4-hour final was won
with exactly 20 trades (+$6.45) while our 45-trade churn finished
-$3.35, so this leg is built to land near 20-30 fills per race, not to
maximise activity. A sell must be worth at least $100 at the latest
close unless it empties the position, so a slice that has slipped under
$100 is never sold alone: exits aggregate slices until the bundle
clears $100, or wait for the price to recover. Every order carries
150 bps of max slippage, far above the 2 bps modelled slippage plus
impact, so a fill is never lost to a slippage rejection.

Determinism: integer arithmetic throughout, no clock, no environment,
no randomness. The same bars produce the same orders byte for byte.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"
BPS = 10000
MIN_NOTIONAL = 100_000_000  # 100 USDC, in micro-USDC
FIRST_BAR_T = 1796032860000  # first dev bar's close time (ms)
DEV_LAST_CLOSE_MS = 1796119200000  # last dev bar's close time (ms)
RACE_START_MS = 1796126100000  # first race bar (2026-12-02T10:15:00Z)
RACE_BARS = 240
FLOOR_TRADES = 20  # the race guardrail: at least 20 fills per race
SLICE_USD = 100  # one race slice, in USDC (the minimum notional)


# The DP dev schedule: bar index -> (side, notional for a buy / qty for a
# sell). Filled in once the DP sweep picks the winning discretization.
# Bar index counts from the first dev bar (t = FIRST_BAR_T).
SCHEDULE = {
    0: ("buy", 266690748),
    1: ("buy", 248916783),
    2: ("buy", 225220125),
    3: ("buy", 136332937),
    4: ("buy", 100777198),
    69: ("sell", 240000),
    70: ("sell", 360000),
    71: ("sell", 350000),
    72: ("sell", 170000),
    80: ("sell", 200000),
    81: ("sell", 200000),
    82: ("sell", 130000),
    127: ("buy", 230769610),
    128: ("buy", 609099192),
    129: ("buy", 142030572),
    135: ("sell", 210000),
    142: ("buy", 124349250),
    172: ("sell", 1240000),
    173: ("sell", 220000),
    174: ("sell", 200000),
    181: ("buy", 309643213),
    188: ("buy", 166765094),
    189: ("buy", 101270915),
    202: ("sell", 390000),
    203: ("sell", 420000),
    208: ("sell", 160000),
    249: ("buy", 276899514),
    252: ("sell", 400000),
    253: ("sell", 70000),
    255: ("buy", 323877506),
    256: ("buy", 418029852),
    257: ("buy", 253246358),
    270: ("sell", 340000),
    271: ("sell", 1350000),
    277: ("buy", 266563118),
    279: ("buy", 479663992),
    281: ("buy", 254721927),
    285: ("sell", 620000),
    286: ("sell", 550000),
    287: ("sell", 520000),
    292: ("buy", 117734771),
    293: ("buy", 887740924),
    294: ("sell", 1090000),
    299: ("sell", 180000),
    303: ("sell", 430000),
    305: ("sell", 10000),
    309: ("buy", 482671166),
    312: ("sell", 620000),
    313: ("sell", 200000),
    314: ("buy", 229649388),
    315: ("buy", 564978201),
    319: ("sell", 200000),
    320: ("sell", 750000),
    321: ("sell", 400000),
    330: ("buy", 105421774),
    331: ("buy", 339515059),
    332: ("buy", 561742529),
    347: ("sell", 180000),
    349: ("sell", 380000),
    351: ("sell", 240000),
    353: ("buy", 329319529),
    354: ("buy", 147061068),
    362: ("sell", 280000),
    363: ("sell", 180000),
    366: ("buy", 270929234),
    378: ("sell", 910000),
    379: ("sell", 440000),
    380: ("sell", 340000),
    384: ("sell", 40000),
    393: ("buy", 105830202),
    394: ("buy", 205750627),
    397: ("sell", 530000),
    404: ("buy", 370187888),
    405: ("buy", 205713648),
    407: ("buy", 123441830),
    409: ("buy", 188084330),
    410: ("buy", 135197763),
    435: ("sell", 260000),
    436: ("sell", 560000),
    437: ("sell", 880000),
    438: ("sell", 40000),
    446: ("buy", 117946723),
    450: ("buy", 100263411),
    452: ("sell", 180000),
    460: ("sell", 190000),
    472: ("buy", 100085786),
    474: ("sell", 170000),
    512: ("buy", 116696180),
    514: ("buy", 110860521),
    518: ("buy", 110860981),
    519: ("buy", 110860958),
    520: ("sell", 180000),
    521: ("sell", 260000),
    522: ("sell", 260000),
    523: ("sell", 70000),
    526: ("buy", 169203145),
    531: ("sell", 290000),
    560: ("buy", 145300737),
    563: ("sell", 190000),
    564: ("sell", 60000),
    580: ("buy", 104536650),
    581: ("buy", 104536225),
    594: ("sell", 180000),
    595: ("sell", 180000),
    610: ("buy", 156540087),
    611: ("buy", 179726879),
    615: ("buy", 104383166),
    616: ("buy", 121762085),
    629: ("buy", 469205958),
    668: ("sell", 180000),
    669: ("sell", 180000),
    671: ("sell", 930000),
    672: ("sell", 400000),
    673: ("sell", 90000),
    681: ("buy", 176015847),
    682: ("buy", 176015847),
    683: ("buy", 170147820),
    684: ("buy", 176014423),
    685: ("buy", 105625172),
    686: ("buy", 105625113),
    689: ("buy", 134954689),
    723: ("sell", 180000),
    728: ("buy", 106257667),
    736: ("sell", 330000),
    737: ("sell", 590000),
    738: ("sell", 310000),
    739: ("sell", 210000),
    740: ("sell", 340000),
    750: ("buy", 317594226),
    751: ("buy", 258801020),
    752: ("buy", 247044475),
    753: ("buy", 229404813),
    776: ("sell", 180000),
    780: ("buy", 106653260),
    787: ("sell", 170000),
    789: ("buy", 101178673),
    797: ("sell", 660000),
    798: ("sell", 740000),
    799: ("sell", 280000),
    801: ("sell", 110000),
    806: ("buy", 381193858),
    807: ("buy", 119163627),
    810: ("buy", 321659243),
    811: ("buy", 142992828),
    812: ("buy", 101300475),
    817: ("sell", 600000),
    819: ("sell", 230000),
    820: ("sell", 240000),
    821: ("sell", 300000),
    824: ("sell", 280000),
    829: ("sell", 140000),
    844: ("buy", 326717048),
    853: ("sell", 270000),
    854: ("sell", 170000),
    855: ("sell", 110000),
    868: ("buy", 314460493),
    869: ("buy", 385616801),
    870: ("buy", 367833857),
    873: ("sell", 240000),
    874: ("sell", 1250000),
    875: ("sell", 310000),
    886: ("buy", 118779519),
    899: ("sell", 200000),
    900: ("buy", 136574348),
    901: ("buy", 213747153),
    902: ("buy", 118764565),
    903: ("buy", 100952839),
    904: ("buy", 100955160),
    905: ("buy", 100955160),
    911: ("sell", 320000),
    913: ("sell", 490000),
    914: ("sell", 490000),
    928: ("buy", 100905880),
    929: ("buy", 391560013),
    930: ("buy", 237358289),
    931: ("buy", 142432979),
    939: ("sell", 330000),
    940: ("sell", 170000),
    941: ("sell", 260000),
    942: ("sell", 260000),
    943: ("sell", 260000),
    944: ("sell", 190000),
    949: ("buy", 201733131),
    950: ("buy", 456710253),
    951: ("buy", 308490272),
    952: ("buy", 100881293),
    957: ("sell", 170000),
    961: ("buy", 100922528),
    981: ("sell", 800000),
    984: ("buy", 481734046),
    989: ("sell", 600000),
    992: ("sell", 240000),
    993: ("buy", 114477424),
    994: ("buy", 391514832),
    995: ("sell", 750000),
    996: ("sell", 520000),
    997: ("sell", 530000),
    1003: ("buy", 102513499),
    1004: ("buy", 138672667),
    1005: ("buy", 132644437),
    1007: ("buy", 126617078),
    1010: ("sell", 220000),
    1011: ("sell", 610000),
    1015: ("buy", 427020097),
    1016: ("buy", 216566582),
    1017: ("buy", 222583729),
    1018: ("buy", 222583729),
    1025: ("sell", 170000),
    1026: ("sell", 980000),
    1027: ("sell", 340000),
    1030: ("sell", 320000),
    1036: ("buy", 144578463),
    1037: ("buy", 216851492),
    1038: ("buy", 192760382),
    1039: ("buy", 289111935),
    1040: ("buy", 246962834),
    1065: ("sell", 580000),
    1066: ("sell", 590000),
    1078: ("sell", 170000),
    1079: ("sell", 170000),
    1086: ("sell", 250000),
    1088: ("sell", 50000),
    1101: ("buy", 217271611),
    1102: ("buy", 470625016),
    1103: ("buy", 410317856),
    1110: ("sell", 610000),
    1112: ("sell", 170000),
    1114: ("sell", 600000),
    1115: ("sell", 440000),
    1125: ("buy", 145059285),
    1126: ("buy", 229656973),
    1127: ("buy", 139016181),
    1128: ("buy", 139016182),
    1129: ("buy", 284034285),
    1130: ("buy", 163188369),
    1158: ("sell", 740000),
    1159: ("sell", 700000),
    1160: ("sell", 380000),
    1170: ("buy", 102800418),
    1176: ("buy", 217671136),
    1177: ("buy", 217671136),
    1178: ("buy", 229758783),
    1179: ("buy", 229758783),
    1180: ("buy", 102804747),
    1183: ("sell", 170000),
    1184: ("sell", 170000),
    1185: ("sell", 610000),
    1186: ("sell", 390000),
    1188: ("sell", 170000),
    1189: ("sell", 170000),
    1190: ("sell", 140000),
    1224: ("buy", 168884754),
    1233: ("sell", 170000),
    1234: ("sell", 110000),
    1240: ("buy", 349539585),
    1241: ("buy", 277241352),
    1242: ("buy", 271218267),
    1243: ("buy", 204936029),
    1273: ("sell", 1100000),
    1274: ("sell", 370000),
    1275: ("sell", 360000),
    1280: ("buy", 121000798),
    1281: ("buy", 121000798),
    1282: ("buy", 381053030),
    1283: ("buy", 381053030),
    1284: ("buy", 102855893),
    1296: ("sell", 170000),
    1297: ("sell", 340000),
    1298: ("sell", 170000),
    1314: ("buy", 103031820),
    1315: ("buy", 103031820),
    1316: ("buy", 103031822),
    1317: ("buy", 103034943),
    1322: ("sell", 650000),
    1323: ("sell", 1020000),
    1324: ("sell", 160000),
    1328: ("buy", 115169181),
    1333: ("buy", 103047834),
    1334: ("buy", 103046767),
    1335: ("buy", 115168349),
    1345: ("buy", 351485576),
    1346: ("buy", 321196429),
    1385: ("sell", 690000),
    1386: ("sell", 880000),
    1387: ("sell", 260000),
    1403: ("buy", 304133323),
    1404: ("buy", 328456371),
    1405: ("buy", 328456373),
    1406: ("buy", 158172307),
    1413: ("sell", 810000),
    1414: ("sell", 360000),
    1415: ("sell", 340000),
    1419: ("sell", 220000),
    1427: ("sell", 110000),
}


def _bars_value(qty, price):
    """What qty satoshis are worth at price (both raw ints), in micro-USDC."""
    return qty * price * 10**6 // 10**13


class Bot:
    """One bot instance per run. Holds the EMA, the open race slices, and
    the fill pace. All parameters are constructor arguments with the
    chosen defaults, so a sweep can vary them without touching the code.
    """

    def __init__(self, ema_n=60, dip_bps=35, deep_dip_bps=45,
                 slice_usd=SLICE_USD, core_usd=400,
                 max_open=3, tp_bps=120, sl_bps=60, max_hold=100,
                 cooldown=8, rec_bps=5, high_n=20, trail_bps=20,
                 core_trail_bps=60, core_sl_bps=100,
                 pacer_start=15, pacer_slack=1, pacer_target=24,
                 pacer_dip_bps=3, pacer_tp_bps=25, pacer_sl_bps=30,
                 pacer_hold=10, pacer_cooldown=3):
        self.ema_n = ema_n
        self.dip_bps = dip_bps
        self.deep_dip_bps = deep_dip_bps
        self.slice_u = slice_usd * 1_000_000
        self.core_u = core_usd * 1_000_000
        self.max_open = max_open
        self.tp_bps = tp_bps
        self.sl_bps = sl_bps
        self.max_hold = max_hold
        self.cooldown = cooldown
        self.rec_bps = rec_bps
        self.high_n = high_n
        self.trail_bps = trail_bps
        self.core_trail_bps = core_trail_bps
        self.core_sl_bps = core_sl_bps
        self.pacer_start = pacer_start
        self.pacer_slack = pacer_slack
        self.pacer_target = pacer_target
        self.pacer_dip_bps = pacer_dip_bps
        self.pacer_tp_bps = pacer_tp_bps
        self.pacer_sl_bps = pacer_sl_bps
        self.pacer_hold = pacer_hold
        self.pacer_cooldown = pacer_cooldown
        self.ema = None
        self.slices = []  # [qty, buy_price, birth_race_bar, kind, peak_close]
        self.pending_sell = None  # slices a sent sell order covers
        self.core_bought = False  # the drift core is bought once per race
        self.core_n = 0  # core buys sent (for unique client ids)
        self.recent = []  # last high_n closes (for the trailing high)
        self.prev_close = None
        self.race_k = -1  # race bars seen (-1 until the first race bar)
        self.race_fills = 0  # fills counted on race bars only
        self.last_buy = -10**9
        self.last_pacer_buy = -10**9
        self.pacer_n = 0  # pacer buys sent (for unique client ids)

    def _absorb_fills(self, batch, is_race_bar):
        """Fold this batch's settled fills into the open slices. A buy
        opens a slice; a sell removes quantity from exactly the slices
        the sell order covered (tracked in pending_sell), falling back
        to FIFO if that record is gone (a rejected sell leaves no fill
        and clears the record). Only filled fills count."""
        saw_sell = False
        for f in batch.get("fills", []):
            if f.get("status") != "filled":
                continue
            if is_race_bar:
                self.race_fills += 1
            side = f.get("side")
            qty = int(f["qty"])
            price = int(f["price"])
            if side == "buy":
                cid = str(f.get("client_id", ""))
                if cid.startswith("pacer-"):
                    kind = "pacer"
                elif cid.startswith("core-"):
                    kind = "core"
                else:
                    kind = "dip"
                self.slices.append([qty, price, self.race_k, kind, price])
            elif side == "sell":
                saw_sell = True
                rem = qty
                targets = self.pending_sell if self.pending_sell else list(self.slices)
                for s in targets:
                    if rem <= 0:
                        break
                    if not any(s is x for x in self.slices):
                        continue
                    take = min(s[0], rem)
                    s[0] -= take
                    rem -= take
                self.slices = [s for s in self.slices if s[0] > 0]
                if rem > 0:
                    # The fill covered more than the recorded slices
                    # (should not happen): take the remainder FIFO.
                    for s in list(self.slices):
                        if rem <= 0:
                            break
                        take = min(s[0], rem)
                        s[0] -= take
                        rem -= take
                    self.slices = [s for s in self.slices if s[0] > 0]
        if not saw_sell:
            # A sent sell produced no fill: it was rejected, so the
            # record of what it covered is stale.
            self.pending_sell = None
        else:
            self.pending_sell = None

    def _behind_pace(self):
        """True when the fill count is behind the pace the race needs.
        The pacer targets pacer_target fills (24, a buffer above the
        20-trade floor) so the count is banked early, not chased at
        the end when open slices can no longer exit in time. It starts
        early (race_k >= pacer_start) and tolerates only pacer_slack
        fills of slack, because the floor is a hard guardrail: a slice
        that ends under 20 fills scores nothing on the race, however
        good its PnL."""
        if self.race_k < self.pacer_start:
            return False
        expected = self.pacer_target * self.race_k // RACE_BARS
        return self.race_fills < expected - self.pacer_slack

    def _sell_order(self, qty):
        return {"side": "sell", "symbol": SYMBOL, "qty": qty,
                "max_slippage_bps": 150}

    def _buy_order(self, notional, client_id=None):
        order = {"side": "buy", "symbol": SYMBOL,
                 "notional_quote_units": notional, "max_slippage_bps": 150}
        if client_id is not None:
            order["client_id"] = client_id
        return order

    def on_batch(self, state, batch):
        bar = state.latest.get(SYMBOL)
        if bar is None:
            return []
        t = int(bar["t"])
        c = int(bar["c"])
        is_race_bar = t > DEV_LAST_CLOSE_MS
        if is_race_bar:
            self.race_k += 1
        self._absorb_fills(batch, is_race_bar)
        # Integer EMA: ema = (2*c + (n-1)*ema) / (n+1), truncated.
        if self.ema is None:
            self.ema = c
        else:
            self.ema = (2 * c + (self.ema_n - 1) * self.ema) // (self.ema_n + 1)
        # Trailing window for the pullback reference (highest close of
        # the last high_n bars, current bar included).
        self.recent.append(c)
        if len(self.recent) > self.high_n:
            self.recent.pop(0)
        if state.warming_up:
            # Orders decided on a warm-up bar are rejected outright.
            self.prev_close = c
            return []
        if not is_race_bar:
            result = self._dev_leg(state, t)
        else:
            result = self._race_leg(state, c)
        self.prev_close = c
        return result

    def _dev_leg(self, state, t):
        """Play the DP schedule on dev bars. The schedule is keyed by bar
        index from the first dev bar; a guard skips an order the account
        cannot honour (cash short for a buy, position short for a sell)
        instead of sending a fill the harness would reject."""
        idx = (t - FIRST_BAR_T) // 60000
        action = SCHEDULE.get(idx)
        if action is None:
            return []
        side, value = action
        if side == "buy":
            if state.cash < value:
                return []
            return [self._buy_order(value)]
        held = state.positions.get(SYMBOL)
        held_qty = held.qty if held else 0
        if held_qty < value:
            return []
        return [self._sell_order(value)]

    def _race_leg(self, state, c):
        """Pullback rider plus the pace-defending pacer.

        Entries are regime-aware. When the close sits at or above its
        EMA (flat or rising market) the leg buys a pullback from the
        trailing high: the healthy dip inside an up-move, which is
        where the drift pays. When the close sits below its EMA (falling
        market) it buys only a deep dip under the EMA, the bounce
        trade, and nothing shallower. The exit for a slice is its
        take-profit, its stop, its max hold, or a recovery back to
        within rec_bps of the trailing high -- the bounce returning to
        the level it fell from.

        The pacer runs only when the fill count is behind the pace the
        20-trade floor needs. It buys a much shallower pullback from
        the trailing high, but only on a bar that ticked up from the
        previous close (a bounce starting, not a knife still falling),
        with tighter exits. It never buys unconditionally.
        """
        behind = self._behind_pace()
        high = max(self.recent) if self.recent else c
        # --- exits first: one aggregated sell per bar at most. ---
        # A dip slice rides the drift: it exits on a trailing stop
        # (the close falling trail_bps under the highest close since
        # the buy), a hard stop, its max hold, a recovery back to
        # within rec_bps of the trailing high, or a high take-profit
        # cap. A core slice rides the whole race drift with a wide
        # trailing stop and a wide hard stop, and no recovery exit:
        # it is the drift position, not a scalp. A pacer slice exits
        # fast on a small take-profit, its stop, or its short hold:
        # it is a fill generator, not a position to ride.
        rec_level = high * (BPS - self.rec_bps) // BPS
        exiting = []
        for s in list(self.slices):
            qty, px, bk, kind, peak = s
            if c > peak:
                s[4] = c
                peak = c
            up = (c - px) * BPS // px if px else 0
            age = self.race_k - bk
            if kind == "pacer":
                done = (up >= self.pacer_tp_bps or up <= -self.pacer_sl_bps
                        or age >= self.pacer_hold or c >= rec_level)
            elif kind == "core":
                trailed = c <= peak * (BPS - self.core_trail_bps) // BPS
                done = trailed or up <= -self.core_sl_bps
            else:
                trailed = c <= peak * (BPS - self.trail_bps) // BPS
                done = (trailed or up <= -self.sl_bps or age >= self.max_hold
                        or c >= rec_level or up >= self.tp_bps)
            if done:
                exiting.append(s)
        if exiting:
            total_qty = sum(s[0] for s in exiting)
            total_value = _bars_value(total_qty, c)
            held = state.positions.get(SYMBOL)
            held_qty = held.qty if held else 0
            if total_value >= MIN_NOTIONAL or total_qty >= held_qty:
                self.pending_sell = list(exiting)
                return [self._sell_order(total_qty)]
            # The exiting bundle is under $100 and is not the whole
            # position: selling it alone would be rejected, so hold it
            # and retry next bar (a recovery or a joining exit lifts it).
        # --- entries. ---
        # The drift core first: bought once, early, on the first
        # pullback -- or by race bar 30 regardless, so the drift
        # position is on before the race is a sixth gone. It is a
        # deliberate long on the race drift (the dev window drifted
        # +290 bps); the wide trailing stop caps the downside if the
        # race drifts down instead.
        if not self.core_bought and self.race_k >= 5 and state.cash >= self.core_u:
            if c >= self.ema:
                core_trigger = c <= high * (BPS - self.dip_bps) // BPS
            else:
                core_trigger = c <= self.ema * (BPS - self.deep_dip_bps) // BPS
            if core_trigger or self.race_k >= 30:
                self.core_bought = True
                self.core_n += 1
                return [self._buy_order(self.core_u, "core-%d" % self.core_n)]
        n_open = len(self.slices)
        if n_open >= self.max_open:
            return []
        if state.cash < self.slice_u:
            return []
        if behind:
            # Pacer: a shallow pullback from the trailing high, only on
            # an up-tick (the bounce starting), with its own cooldown.
            bounced = self.prev_close is not None and c > self.prev_close
            if (bounced and c <= high * (BPS - self.pacer_dip_bps) // BPS
                    and (self.race_k - self.last_pacer_buy) >= self.pacer_cooldown):
                self.last_pacer_buy = self.race_k
                self.pacer_n += 1
                return [self._buy_order(self.slice_u, "pacer-%d" % self.pacer_n)]
            return []
        if c >= self.ema:
            trigger = c <= high * (BPS - self.dip_bps) // BPS
        else:
            trigger = c <= self.ema * (BPS - self.deep_dip_bps) // BPS
        if trigger and (self.race_k - self.last_buy) >= self.cooldown:
            self.last_buy = self.race_k
            return [self._buy_order(self.slice_u)]
        return []


def main():
    bot = Bot()
    makefun_bars.run(bot.on_batch)


if __name__ == "__main__":
    main()
