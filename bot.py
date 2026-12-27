"""Banda Odds Desk: live paper prediction-market bot for predicted.gg.

Idea in one line: harvest the favorite-longshot carry on near-certain
contracts, diversified across many unrelated events, sized so no single
surprise can hurt the week.

The venue serves no quote endpoints, so the bot never guesses a price:
every entry is a resting limit buy at or below a per-contract ceiling.
A fill therefore always happens at a price the desk already accepted.
Ceilings start a little under fair value and step up slowly (never past
a hard max) while an order rests unfilled, which spreads fills across
UTC days. Most of the book resolves inside the race window and settles
at $1; the rest are long-dated favorites marked at the deadline.
Guards: per-contract and per-cluster caps, a gross cap, a stop that
exits a contract whose mark collapses (thesis broken), a daily-loss
halt on new buys, and a drawdown halt. Stdlib only; the API key is read
from a JSON secret file outside the repo, state is restart-safe, and
every race order is tagged mf1.<commit8>.<n> with a monotonic counter.
Only prediction contracts are traded; the resting spot bind order is
placed separately by bind.py and never fills.
"""
from __future__ import annotations

import json
import math
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
SECRET_FILE = os.environ.get("PREDICTED_SECRET_FILE", "")
STATE_FILE = Path(os.environ.get("BOT_STATE_FILE", "bot-state.json"))
LOG_FILE = os.environ.get("BOT_LOG_FILE", "")
COMMIT8 = os.environ.get("RACE_COMMIT8", "")
DRY = os.environ.get("DRY_RUN", "") == "1"
TICK = int(os.environ.get("TICK_SECONDS", "600"))
UA = "banda-odds-desk/1.0"

# symbol -> (start limit, hard max limit, cap as fraction of equity, cluster)
# Side is in the symbol. Prices are probabilities in (0, 1).
UNIVERSE = {
    # Near-certain NOs resolving 2027-01-01, inside the window.
    "WILL_JESUS_CHRIST_RETURN_BEFORE_2027_NO.POLYMARKET": (0.990, 0.996, 0.022, "jan1"),
    "TRUMP_OUT_AS_PRESIDENT_BEFORE_2027_NO.POLYMARKET": (0.990, 0.996, 0.022, "jan1"),
    "PUTIN_OUT_BEFORE_2027_346_NO.POLYMARKET": (0.990, 0.996, 0.022, "jan1"),
    "XI_JINPING_OUT_BEFORE_2027_NO.POLYMARKET": (0.990, 0.996, 0.022, "jan1"),
    "JENSEN_HUANG_ANNOUNCED_RESIGNATION_OR_REM_0557755C_NO.POLYMARKET": (0.985, 0.995, 0.022, "jan1"),
    "PETE_HEGSETH_OUT_AS_SECRETARY_OF_DEFENSE_729EE4F1_NO.POLYMARKET": (0.985, 0.995, 0.020, "jan1"),
    "CLARITY_ACT_SIGNED_INTO_LAW_IN_2026_NO.POLYMARKET": (0.985, 0.995, 0.022, "jan1"),
    "WILL_THE_IRANIAN_REGIME_FALL_BY_THE_END_OF_2026_NO.POLYMARKET": (0.985, 0.995, 0.020, "jan1"),
    "WILL_THE_US_INVADE_IRAN_BEFORE_2027_NO.POLYMARKET": (0.985, 0.995, 0.020, "jan1"),
    "WILL_THE_US_INVADE_CUBA_IN_2026_NO.POLYMARKET": (0.985, 0.995, 0.020, "cuba"),
    "US_STRIKE_ON_CUBA_BY_DECEMBER_31_NO.POLYMARKET": (0.980, 0.992, 0.018, "cuba"),
    "CUBAN_REGIME_FALLS_IN_2026_NO.POLYMARKET": (0.985, 0.995, 0.018, "cuba"),
    "MIGUEL_DAZ_CANEL_OUT_AS_LEADER_OF_CUBA_BY_ACF2C3B8_NO.POLYMARKET": (0.980, 0.992, 0.016, "cuba"),
    "CUBA_LEADER_MIGUEL_DIAZ_CANEL_IN_US_CUSTO_C97F6E2D_NO.POLYMARKET": (0.985, 0.995, 0.016, "cuba"),
    "HOUTHIS_CAPTURE_TAIZ_CITY_BY_DECEMBER_31_NO.POLYMARKET": (0.980, 0.992, 0.018, "jan1"),
    "RUSSIA_X_UKRAINE_CEASEFIRE_BY_DECEMBER_31_2026_NO.POLYMARKET": (0.960, 0.985, 0.018, "jan1"),
    "WILL_NICOLS_MADURO_BE_THE_LEADER_OF_VENE_B71919E5_YES.POLYMARKET": (0.900, 0.955, 0.012, "jan1"),
    # Ceasefires continuing: real two-sided risk, small and capped as a cluster.
    "ISRAEL_X_IRAN_CEASEFIRE_CONTINUES_THROUG_839407D2_YES.POLYMARKET": (0.920, 0.970, 0.012, "ceasefire"),
    "ISRAEL_X_IRAN_CEASEFIRE_CONTINUES_THROUG_4D0D0E11_YES.POLYMARKET": (0.900, 0.960, 0.012, "ceasefire"),
    "US_X_IRAN_EFFECTIVE_CEASEFIRE_CONTINUES_378A9D4E_YES.POLYMARKET": (0.900, 0.960, 0.012, "ceasefire"),
    # Bitcoin levels into Dec 31 (spot checked at build; limits do the work).
    "WILL_BITCOIN_DIP_TO_35000_BY_DECEMBER_31_E4B4F639_NO.POLYMARKET": (0.985, 0.995, 0.018, "btc"),
    "WILL_BITCOIN_DIP_TO_40000_BY_DECEMBER_31_5AFB6E1A_NO.POLYMARKET": (0.965, 0.990, 0.018, "btc"),
    "WILL_BITCOIN_REACH_60K_IN_DECEMBER_2026_NO.POLYMARKET": (0.940, 0.975, 0.015, "btc"),
    "WILL_BITCOIN_REACH_52PT5K_IN_DECEMBER_2026_NO.POLYMARKET": (0.700, 0.800, 0.010, "btc"),
    # Long-dated favorites, marked at the deadline.
    "WILL_THERE_BE_NO_CHANGE_IN_FED_INTEREST_AD820E18_YES.POLYMARKET": (0.840, 0.900, 0.018, "fed"),
    "WILL_THE_FED_INCREASE_INTEREST_RATES_BY_26AC6432_NO.POLYMARKET": (0.970, 0.990, 0.012, "fed"),
    "WILL_SATOSHI_MOVE_ANY_BITCOIN_BY_JUNE_30_2027_NO.POLYMARKET": (0.950, 0.980, 0.015, "long"),
    "WILL_MANCHESTER_UNITED_WIN_THE_2026_27_EN_37E346E2_NO.POLYMARKET": (0.985, 0.995, 0.015, "long"),
    "WILL_ASTON_VILLA_WIN_THE_2026_27_ENGLISH_D9130F6C_NO.POLYMARKET": (0.960, 0.985, 0.012, "long"),
    "WILL_JOHN_MCENTEE_WIN_THE_2028_US_PRESIDE_F36E234B_NO.POLYMARKET": (0.985, 0.995, 0.015, "long"),
    "WILL_JOHN_MCENTEE_WIN_THE_2028_REPUBLICAN_294669EA_NO.POLYMARKET": (0.970, 0.990, 0.012, "long"),
    "WILL_MIKE_JOHNSON_WIN_THE_2028_REPUBLICAN_FFA5D00E_NO.POLYMARKET": (0.960, 0.985, 0.012, "long"),
    "WILL_PERSON_A_WIN_THE_2028_DEMOCRATIC_PRE_A17BABB3_NO.POLYMARKET": (0.960, 0.985, 0.012, "long"),
    "WILL_PETE_BUTTIGIEG_WIN_THE_2028_DEMOCRAT_83CAD150_NO.POLYMARKET": (0.900, 0.950, 0.010, "long"),
    "WILL_GAVIN_NEWSOM_WIN_THE_2028_US_PRESIDE_9319F0CC_NO.POLYMARKET": (0.900, 0.950, 0.010, "long"),
    "WILL_DAVID_LISNARD_WIN_THE_2027_FRENCH_PR_A13B490C_NO.POLYMARKET": (0.960, 0.985, 0.010, "france"),
    "WILL_DOMINIQUE_DE_VILLEPIN_WIN_THE_2027_F_540E8629_NO.POLYMARKET": (0.950, 0.980, 0.010, "france"),
    "WILL_JEAN_LUC_MLENCHON_WIN_THE_2027_FRENC_08B0E0A4_NO.POLYMARKET": (0.900, 0.950, 0.010, "france"),
    "WILL_DOUARD_PHILIPPE_WIN_THE_2027_FRENCH_B6819D8A_NO.POLYMARKET": (0.880, 0.940, 0.010, "france"),
    "WILL_JORDAN_BARDELLA_WIN_THE_2027_FRENCH_6C2A187B_NO.POLYMARKET": (0.720, 0.800, 0.008, "france"),
    "CUBAN_REGIME_FALLS_BY_JUNE_30_2027_NO.POLYMARKET": (0.930, 0.970, 0.010, "cuba"),
    "CUBA_LEADER_MIGUEL_DIAZ_CANEL_IN_US_CUSTO_5F366003_NO.POLYMARKET": (0.930, 0.970, 0.010, "cuba"),
}
CLUSTER_CAP = {"jan1": 0.30, "cuba": 0.09, "ceasefire": 0.03, "btc": 0.045,
               "fed": 0.026, "long": 0.13, "france": 0.035}
GROSS_CAP = 0.50          # total position value / equity, hard ceiling
ESCALATE_STEP = 0.0015    # limit step-up while resting unfilled
ESCALATE_AFTER = 3 * 3600  # seconds resting before a step-up
STOP_DROP = 0.12          # exit if mark falls this far below avg cost
DAY_LOSS = -0.005         # halt new buys for the UTC day past this
MAX_DD = 0.010            # halt new buys 12h past this drawdown from peak
MIN_QTY = 5.0


def log(msg: str) -> None:
    line = f"{datetime.now(timezone.utc).isoformat()} {msg}"
    print(line, flush=True)
    if LOG_FILE:
        with open(LOG_FILE, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")


def http_json(url: str, payload=None, key: str = "", method: str = ""):
    data = None if payload is None else json.dumps(payload).encode()
    headers = {"Content-Type": "application/json", "User-Agent": UA,
               "Accept": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    verb = method or ("GET" if payload is None else "POST")
    last_exc = None
    for attempt in range(4):
        req = urllib.request.Request(url, data=data, headers=headers, method=verb)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.status, json.loads(resp.read().decode())
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode(errors="replace")
            try:
                return exc.code, json.loads(raw)
            except json.JSONDecodeError:
                return exc.code, {"raw": raw[:400]}
        except Exception as exc:  # truncated chunked reads happen; retry reads
            last_exc = exc
            if verb != "GET":
                raise
            time.sleep(2 * (attempt + 1))
    raise last_exc


def load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text())
        except json.JSONDecodeError:
            log("state file unreadable, starting fresh")
    return {}


def save_state(st: dict) -> None:
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=1, sort_keys=True))
    tmp.replace(STATE_FILE)


def cap_scale(today: str) -> float:
    """Deploy in tranches across UTC days so fills spread over the week."""
    return {"2026-12-27": 0.70, "2026-12-28": 0.85}.get(today, 1.0)


def place_order(key: str, st: dict, payload: dict) -> dict:
    """One tagged order; ambiguous POSTs are resolved by client_order_id."""
    st["counter"] = int(st.get("counter", 0)) + 1
    tag = f"mf1.{COMMIT8}.{st['counter']}"
    payload = dict(payload, client_order_id=tag)
    st["pending"] = {"tag": tag, "payload": payload, "at": time.time()}
    save_state(st)  # pending recorded before anything leaves the box
    if DRY:
        log(f"dry order {tag} {json.dumps(payload)}")
        st.pop("pending", None)
        save_state(st)
        return {"status": "dry", "filled_qty": "0"}
    try:
        status, body = http_json(f"{API}/v1/orders", payload, key=key)
    except Exception as exc:
        # The order may or may not exist; the tag is the idempotency key.
        log(f"order {tag} POST ambiguous ({exc}); checking by tag")
        _, found = http_json(f"{API}/v1/orders?client_order_id={tag}", key=key)
        items = found.get("items", []) if isinstance(found, dict) else []
        st.pop("pending", None)
        save_state(st)
        if items:
            log(f"order {tag} exists status={items[0].get('status')}")
            return items[0]
        log(f"order {tag} not found after ambiguous POST; not retrying")
        return {}
    order = body.get("order", {}) if isinstance(body, dict) else {}
    st.pop("pending", None)
    if status < 300 and order:
        filled = float(order.get("filled_qty", 0) or 0)
        fees = float(order.get("fees", 0) or 0)
        if filled > 0:
            st["fills"] = int(st.get("fills", 0)) + 1
            if "fee_note" not in st:
                st["fee_note"] = f"first fill fees={fees} qty={filled}"
                log(f"measured {st['fee_note']}")
        log(f"order {tag} {payload['side']} {payload.get('qty')} "
            f"{payload['symbol'][:44]} px={payload.get('limit_price', 'mkt')} "
            f"http={status} status={order.get('status')} filled={filled} fees={fees}")
    else:
        log(f"order {tag} refused http={status}: {json.dumps(body)[:300]}")
    save_state(st)
    return order


def cancel_order(key: str, order_id: str) -> bool:
    try:
        status, _ = http_json(f"{API}/v1/orders/{order_id}", key=key, method="DELETE")
        return status < 300
    except Exception as exc:
        log(f"cancel {order_id} failed: {exc}")
        return False


def tick(key: str, st: dict) -> None:
    now = datetime.now(timezone.utc)
    today = now.strftime("%Y-%m-%d")
    _, account = http_json(f"{API}/v1/account", key=key)
    equity = float(account.get("equity", account.get("cash", 0)) or 0)
    if equity <= 0:  # fall back to domain equity sum / cash
        equity = float(account.get("cash", 0) or 0)
    _, pos_body = http_json(f"{API}/v1/positions", key=key)
    positions = {}
    for item in pos_body.get("items", []) if isinstance(pos_body, dict) else []:
        if item.get("asset_class") == "prediction":
            positions[item["symbol"]] = item
    _, ord_body = http_json(f"{API}/v1/orders?status=open&limit=200", key=key)
    open_orders = {}
    for item in ord_body.get("items", []) if isinstance(ord_body, dict) else []:
        if item.get("asset_class") == "prediction":
            open_orders.setdefault(item["symbol"], []).append(item)

    # Guards on equity path.
    st["peak_equity"] = max(float(st.get("peak_equity", equity)), equity)
    if st.get("day") != today:
        st["day"] = today
        st["day_start_equity"] = equity
    day_ret = equity / float(st["day_start_equity"]) - 1.0
    dd = 1.0 - equity / float(st["peak_equity"])
    halted = ""
    if day_ret <= DAY_LOSS:
        halted = f"day_loss {day_ret:.4f}"
    if dd >= MAX_DD:
        st["halt_until"] = time.time() + 12 * 3600
        halted = f"drawdown {dd:.4f}"
    if time.time() < float(st.get("halt_until", 0)):
        halted = halted or "drawdown_halt"

    # Stop exits first: a collapsed mark means the thesis broke.
    for sym, pos in positions.items():
        qty = float(pos.get("qty", 0) or 0)
        mark = float(pos.get("mark_price", 0) or 0)
        cost = float(pos.get("avg_cost", 0) or 0)
        if qty > 0 and cost > 0 and 0.02 < mark < cost - STOP_DROP:
            log(f"stop exit {sym[:44]} mark={mark:.3f} cost={cost:.3f}")
            place_order(key, st, {
                "symbol": sym, "asset_class": "prediction", "side": "sell",
                "type": "market", "qty": f"{qty:.2f}", "time_in_force": "gtc",
                "position_effect": "close",
            })

    gross = sum(float(p.get("market_value", 0) or 0) for p in positions.values())
    cluster_value: dict[str, float] = {}
    for sym, pos in positions.items():
        cluster = UNIVERSE.get(sym, (0, 0, 0, "other"))[3]
        cluster_value[cluster] = cluster_value.get(cluster, 0.0) + float(
            pos.get("market_value", 0) or 0)
    scale = cap_scale(today)
    placed = 0
    if not halted:
        for sym, (start_px, max_px, cap, cluster) in UNIVERSE.items():
            pos = positions.get(sym, {})
            pos_value = float(pos.get("market_value", 0) or 0)
            target = cap * scale * equity
            resting = [o for o in open_orders.get(sym, [])
                       if o.get("side") == "buy"]
            if resting:
                order = resting[0]
                limit_px = float(order.get("limit_price", start_px) or start_px)
                age = time.time() - float(st.get("order_since", {}).get(sym, time.time()))
                # Step the ceiling up slowly while unfilled, never past max.
                if (age >= ESCALATE_AFTER and limit_px < max_px
                        and float(order.get("filled_qty", 0) or 0) == 0):
                    if cancel_order(key, order["id"]):
                        st.setdefault("order_since", {})[sym] = time.time()
                        new_px = round(min(max_px, limit_px + ESCALATE_STEP), 3)
                        qty = math.floor(((target - pos_value) / new_px) * 100) / 100
                        if qty >= MIN_QTY:
                            place_order(key, st, {
                                "symbol": sym, "asset_class": "prediction",
                                "side": "buy", "type": "limit",
                                "qty": f"{qty:.2f}", "limit_price": f"{new_px:.3f}",
                                "time_in_force": "gtc",
                            })
                            placed += 1
                continue
            if pos_value >= 0.92 * target:
                continue
            if gross >= GROSS_CAP * equity:
                break
            if cluster_value.get(cluster, 0.0) >= CLUSTER_CAP.get(cluster, 0.05) * equity:
                continue
            limit_px = float(st.get("limits", {}).get(sym, start_px))
            limit_px = min(limit_px, max_px)
            want = min(target - pos_value, GROSS_CAP * equity - gross)
            qty = math.floor((want / limit_px) * 100) / 100
            if qty < MIN_QTY:
                continue
            st.setdefault("order_since", {})[sym] = time.time()
            order = place_order(key, st, {
                "symbol": sym, "asset_class": "prediction", "side": "buy",
                "type": "limit", "qty": f"{qty:.2f}",
                "limit_price": f"{limit_px:.3f}", "time_in_force": "gtc",
            })
            if order:
                placed += 1
                gross += qty * limit_px
                cluster_value[cluster] = cluster_value.get(cluster, 0.0) + qty * limit_px
    save_state(st)
    log(f"tick equity={equity:.2f} gross={gross:.2f} "
        f"gross_frac={gross / equity if equity else 0:.3f} positions={len(positions)} "
        f"open_orders={sum(len(v) for v in open_orders.values())} placed={placed} "
        f"fills_state={st.get('fills', 0)} counter={st.get('counter', 0)} "
        f"day_ret={day_ret:.5f} dd={dd:.5f} guard={halted or 'none'}")


def main() -> None:
    if not COMMIT8:
        raise SystemExit("RACE_COMMIT8 is required for order tags")
    secret = json.loads(Path(SECRET_FILE).read_text())
    key = secret["api_key"]
    st = load_state()
    log(f"banda-odds-desk start commit8={COMMIT8} tick={TICK}s dry={DRY} "
        f"counter={st.get('counter', 0)}")
    while True:
        try:
            tick(key, st)
        except Exception as exc:
            log(f"tick error: {exc!r}")
        if os.environ.get("ONCE") == "1":
            break
        time.sleep(TICK)


if __name__ == "__main__":
    main()
