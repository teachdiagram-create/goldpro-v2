"""
GoldPro V2 — Per-Strategy Backtest Engine
تست هر استراتژی به صورت جداگانه (بدون اولویت‌بندی و بدون فیلتر گرید)
"""
import requests
import pandas as pd
import numpy as np
from datetime import datetime

from src.config import TWELVEDATA_KEY, SYMBOL
from src.indicators import add_indicators
from src.telegram_bot import send_telegram

# ایمپورت استراتژی‌ها
from src.strategy import (
    detect_double_top_sell,
    detect_double_bottom_buy,
    detect_trend_signal,
    check_divergence,
)
from src.strategy_momentum import detect_momentum_signal
from src.strategy_trend_hunter import detect_trend_hunter_signal
from src.strategy_v6 import detect_v6_signal
from src.strategy_ny_breakout import detect_ny_breakout_signal
from src.strategy_liquidity_sweep import detect_liquidity_sweep_signal


# ══════════════════════════════════════════════════════════════
#  دریافت داده
# ══════════════════════════════════════════════════════════════
def fetch_history(timeframe: str = "5min", outputsize: int = 5000) -> pd.DataFrame:
    url = "https://api.twelvedata.com/time_series"
    params = {
        "symbol": SYMBOL,
        "interval": timeframe,
        "outputsize": outputsize,
        "apikey": TWELVEDATA_KEY,
        "format": "JSON",
    }
    r = requests.get(url, params=params, timeout=30)
    r.raise_for_status()
    data = r.json()

    if "values" not in data:
        raise RuntimeError(f"TwelveData error: {data}")

    df = pd.DataFrame(data["values"])
    df["datetime"] = pd.to_datetime(df["datetime"])
    df = df.sort_values("datetime").reset_index(drop=True)

    for col in ["open", "high", "low", "close"]:
        df[col] = df[col].astype(float)

    return df


# ══════════════════════════════════════════════════════════════
#  شبیه‌سازی معامله
# ══════════════════════════════════════════════════════════════
def simulate_trade(df: pd.DataFrame, entry_idx: int, side: str,
                   sl: float, tp: float, entry_price: float,
                   max_bars: int = 200) -> dict:
    for i in range(entry_idx + 1, min(entry_idx + max_bars, len(df))):
        bar = df.iloc[i]
        high = float(bar["high"])
        low = float(bar["low"])

        if side == "BUY":
            if low <= sl:
                return {"result": "LOSS", "exit_price": sl, "exit_idx": i,
                        "bars": i - entry_idx, "pnl": sl - entry_price}
            if high >= tp:
                return {"result": "WIN", "exit_price": tp, "exit_idx": i,
                        "bars": i - entry_idx, "pnl": tp - entry_price}
        else:
            if high >= sl:
                return {"result": "LOSS", "exit_price": sl, "exit_idx": i,
                        "bars": i - entry_idx, "pnl": entry_price - sl}
            if low <= tp:
                return {"result": "WIN", "exit_price": tp, "exit_idx": i,
                        "bars": i - entry_idx, "pnl": entry_price - tp}

    last_bar = df.iloc[min(entry_idx + max_bars, len(df) - 1)]
    exit_price = float(last_bar["close"])
    pnl = (exit_price - entry_price) if side == "BUY" else (entry_price - exit_price)
    return {"result": "TIMEOUT", "exit_price": exit_price,
            "exit_idx": entry_idx + max_bars, "bars": max_bars, "pnl": pnl}


# ══════════════════════════════════════════════════════════════
#  محاسبه آمار
# ══════════════════════════════════════════════════════════════
def calculate_stats(trades: list) -> dict:
    if not trades:
        return {"total": 0, "wins": 0, "losses": 0, "timeouts": 0,
                "win_rate": 0, "total_pnl": 0, "profit_factor": 0,
                "avg_win": 0, "avg_loss": 0, "best": 0, "worst": 0,
                "max_drawdown": 0}

    wins = [t for t in trades if t["result"] == "WIN"]
    losses = [t for t in trades if t["result"] == "LOSS"]
    timeouts = [t for t in trades if t["result"] == "TIMEOUT"]

    total_win_pnl = sum(t["pnl"] for t in wins)
    total_loss_pnl = abs(sum(t["pnl"] for t in losses))

    equity = [0]
    for t in trades:
        equity.append(equity[-1] + t["pnl"])

    peak = equity[0]
    max_dd = 0
    for val in equity:
        if val > peak:
            peak = val
        dd = peak - val
        if dd > max_dd:
            max_dd = dd

    return {
        "total": len(trades),
        "wins": len(wins),
        "losses": len(losses),
        "timeouts": len(timeouts),
        "win_rate": round(len(wins) / len(trades) * 100, 1) if trades else 0,
        "total_pnl": round(sum(t["pnl"] for t in trades), 2),
        "profit_factor": round(total_win_pnl / total_loss_pnl, 2) if total_loss_pnl > 0 else float("inf"),
        "avg_win": round(total_win_pnl / len(wins), 2) if wins else 0,
        "avg_loss": round(total_loss_pnl / len(losses), 2) if losses else 0,
        "best": round(max(t["pnl"] for t in trades), 2) if trades else 0,
        "worst": round(min(t["pnl"] for t in trades), 2) if trades else 0,
        "max_drawdown": round(max_dd, 2),
    }


# ══════════════════════════════════════════════════════════════
#  بک‌تست هر استراتژی به صورت جداگانه
# ══════════════════════════════════════════════════════════════
def backtest_single_strategy(df_m5, df_m15, strategy_name: str) -> list:
    trades = []
    start_idx = 100
    end_idx = len(df_m5) - 100

    if end_idx <= start_idx:
        return trades

    m15_times_ns = df_m15["datetime"].astype("int64").values
    m5_times_ns = df_m5["datetime"].astype("int64").values

    i = start_idx
    while i < end_idx:
        current_time_ns = int(m5_times_ns[i])
        m15_positions = int(np.searchsorted(m15_times_ns, current_time_ns, side="right")) - 1

        if m15_positions < 60:
            i += 1
            continue

        df_m5_window = df_m5.iloc[:i + 1].copy()
        df_m15_window = df_m15.iloc[:m15_positions + 1].copy()

        signal = None
        try:
            if strategy_name == "TREND":
                closed_m5 = df_m5_window.iloc[:-1]
                setup = detect_trend_signal(closed_m5, df_m15=df_m15_window)
                if setup:
                    from src.config import compute_sl_tp
                    price = float(closed_m5.iloc[-1]["close"])
                    atr_ = float(closed_m5.iloc[-1]["atr"])
                    sl, tp, sd, td, rr = compute_sl_tp(setup["direction"], price, atr_, strategy="TREND")
                    if sl:
                        signal = {"side": setup["direction"], "entry": price,
                                  "sl": sl, "tp": tp, "rr": rr}
            elif strategy_name == "MOMENTUM":
                setup = detect_momentum_signal(df_m5_window, df_m15_window)
                if setup:
                    signal = {"side": setup["direction"], "entry": setup["entry"],
                              "sl": setup["sl"], "tp": setup["tp"], "rr": setup["rr"]}
            elif strategy_name == "TREND_HUNTER":
                setup = detect_trend_hunter_signal(df_m5_window, df_m15_window)
                if setup:
                    signal = {"side": setup["direction"], "entry": setup["entry"],
                              "sl": setup["sl"], "tp": setup["tp"], "rr": setup["rr"]}
            elif strategy_name == "V6_STRUCTURE":
                setup = detect_v6_signal(df_m5_window, df_m15_window)
                if setup:
                    closed_m5 = df_m5_window.iloc[:-1]
                    price = float(closed_m5.iloc[-1]["close"])
                    atr_ = float(closed_m5.iloc[-1]["atr"])
                    if setup["direction"] == "BUY":
                        sl_price = setup["local_low"] - (0.5 * atr_)
                        tp_price = price + (price - sl_price) * 1.5
                    else:
                        sl_price = setup["local_high"] + (0.5 * atr_)
                        tp_price = price - (sl_price - price) * 1.5
                    signal = {"side": setup["direction"], "entry": price,
                              "sl": sl_price, "tp": tp_price}
            elif strategy_name == "NY_BREAKOUT":
                setup = detect_ny_breakout_signal(df_m5_window)
                if setup:
                    closed_m5 = df_m5_window.iloc[:-1]
                    price = float(closed_m5.iloc[-1]["close"])
                    if setup["direction"] == "BUY":
                        sl_price = setup["sl_candle_low"]
                        tp_price = price + (price - sl_price) * 2.5
                    else:
                        sl_price = setup["sl_candle_high"]
                        tp_price = price - (sl_price - price) * 2.5
                    signal = {"side": setup["direction"], "entry": price,
                              "sl": sl_price, "tp": tp_price}
            elif strategy_name == "LIQ_SWEEP":
                setup = detect_liquidity_sweep_signal(df_m5_window, df_m15_window)
                if setup:
                    signal = {"side": setup["direction"], "entry": setup["entry"],
                              "sl": setup["sl"], "tp": setup["tp"], "rr": setup["rr"]}
            elif strategy_name == "RANGE":
                closed_m5 = df_m5_window.iloc[:-1]
                rsi_series = closed_m5["rsi"]
                price = float(closed_m5.iloc[-1]["close"])
                atr_ = float(closed_m5.iloc[-1]["atr"])
                adx_ = float(closed_m5.iloc[-1]["adx"])
                if adx_ < 22:
                    sell_setup = detect_double_top_sell(rsi_series, df=closed_m5)
                    if sell_setup:
                        sl = price + 1.0 * atr_
                        tp = price - 1.5 * atr_
                        signal = {"side": "SELL", "entry": price, "sl": sl, "tp": tp}
                    else:
                        buy_setup = detect_double_bottom_buy(rsi_series, df=closed_m5)
                        if buy_setup:
                            sl = price - 1.0 * atr_
                            tp = price + 1.5 * atr_
                            signal = {"side": "BUY", "entry": price, "sl": sl, "tp": tp}
        except Exception:
            signal = None

        if signal:
            result = simulate_trade(df_m5, i, signal["side"], signal["sl"], signal["tp"], signal["entry"])
            trades.append({
                "strategy": strategy_name,
                "side": signal["side"],
                "entry": signal["entry"],
                "sl": signal["sl"],
                "tp": signal["tp"],
                "idx": i,
                "time": str(df_m5.iloc[i]["datetime"]),
                **result,
            })
            i = result["exit_idx"] + 1
        else:
            i += 1

    return trades


# ══════════════════════════════════════════════════════════════
#  Main
# ══════════════════════════════════════════════════════════════
def main():
    print("=" * 60)
    print("🧪 GoldPro V2 — Per-Strategy Backtest")
    print("=" * 60)

    lines = ["🧪 <b>GoldPro V2 — Per-Strategy Backtest</b>\n"]
    lines.append(f"📅 {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}\n")

    try:
        print("📥 دریافت داده M5 و M15...")
        df_m5 = fetch_history("5min", outputsize=5000)
        df_m15 = fetch_history("15min", outputsize=5000)

        df_m5 = add_indicators(df_m5)
        df_m15 = add_indicators(df_m15)

        print(f"  M5:  {len(df_m5)} کندل")
        print(f"  M15: {len(df_m15)} کندل")

        strategies = ["TREND", "MOMENTUM", "TREND_HUNTER", "V6_STRUCTURE", "NY_BREAKOUT", "LIQ_SWEEP", "RANGE"]
        all_results = {}

        for strat in strategies:
            print(f"\n🔍 تست {strat}...")
            trades = backtest_single_strategy(df_m5, df_m15, strat)
            stats = calculate_stats(trades)
            all_results[strat] = stats

            print(f"  Trades: {stats['total']} | W: {stats['wins']} | L: {stats['losses']} | "
                  f"WR: {stats['win_rate']}% | PnL: {stats['total_pnl']} | PF: {stats['profit_factor']}")

            lines.append(f"\n<b>{strat}</b>:")
            lines.append(f"  Trades: {stats['total']} | W: {stats['wins']} | L: {stats['losses']}")
            lines.append(f"  WR: {stats['win_rate']}% | PnL: {stats['total_pnl']} | PF: {stats['profit_factor']}")
            lines.append(f"  MaxDD: {stats['max_drawdown']}")

        print("\n📨 Sending backtest report to Telegram...")
        send_telegram("\n".join(lines))
        print("✅ Done")

    except Exception as e:
        print(f"❌ Error: {e}")
        try:
            send_telegram(f"❌ خطا در بک‌تست: {e}")
        except Exception:
            pass


if __name__ == "__main__":
    main()