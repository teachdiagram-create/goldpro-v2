"""
GoldPro V2 — Full System Backtest Engine
تست کل استراتژی‌ها با استفاده از evaluate_all_signals
"""
import requests
import pandas as pd
import numpy as np
from datetime import datetime, timedelta, timezone

from src.config import TWELVEDATA_KEY, SYMBOL
from src.indicators import add_indicators
from src.signal_logic import evaluate_all_signals
from src.telegram_bot import send_telegram


# ══════════════════════════════════════════════════════════════
#  دریافت داده تاریخی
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
#  شبیه‌سازی یک معامله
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
                return {
                    "result": "LOSS", "exit_price": sl, "exit_idx": i,
                    "bars": i - entry_idx, "pnl": sl - entry_price,
                }
            if high >= tp:
                return {
                    "result": "WIN", "exit_price": tp, "exit_idx": i,
                    "bars": i - entry_idx, "pnl": tp - entry_price,
                }
        else:  # SELL
            if high >= sl:
                return {
                    "result": "LOSS", "exit_price": sl, "exit_idx": i,
                    "bars": i - entry_idx, "pnl": entry_price - sl,
                }
            if low <= tp:
                return {
                    "result": "WIN", "exit_price": tp, "exit_idx": i,
                    "bars": i - entry_idx, "pnl": entry_price - tp,
                }

    last_bar = df.iloc[min(entry_idx + max_bars, len(df) - 1)]
    exit_price = float(last_bar["close"])
    pnl = (exit_price - entry_price) if side == "BUY" else (entry_price - exit_price)
    return {
        "result": "TIMEOUT", "exit_price": exit_price,
        "exit_idx": entry_idx + max_bars,
        "bars": max_bars, "pnl": pnl,
    }


# ══════════════════════════════════════════════════════════════
#  اجرای بک‌تست کل سیستم
# ══════════════════════════════════════════════════════════════
def backtest_full_system(df_m5: pd.DataFrame, df_m15: pd.DataFrame) -> list:
    """
    برای هر کندل M5، پنجره M15 متناظر را پیدا کرده و
    evaluate_all_signals را صدا می‌زند. سیگنال‌های خروجی شبیه‌سازی می‌شوند.
    """
    trades = []
    start_idx = 100
    end_idx = len(df_m5) - 100

    if end_idx <= start_idx:
        return trades

    # ایندکس M15 بر اساس زمان (برای یافتن سریع پنجره متناظر)
    m15_times = df_m15["datetime"].values

    i = start_idx
    while i < end_idx:
        current_time = df_m5.iloc[i]["datetime"]

        # پیدا کردن آخرین کندل M15 که زمانش <= current_time است
        m15_positions = np.searchsorted(m15_times, current_time, side="right") - 1
        if m15_positions < 60:
            i += 1
            continue

        # پنجره‌های داده تا این کندل
        df_m5_window = df_m5.iloc[:i + 1].copy()
        df_m15_window = df_m15.iloc[:m15_positions + 1].copy()

        # برای اینکه evaluate_all_signals از کندل بسته‌شده استفاده کند،
        # یک کندل اضافه (کندل فعلی) را به عنوان آخرین کندل باز نگه می‌داریم.
        # در واقع evaluate_all_signals خودش iloc[:-1] می‌زند، پس باید داده تا خود کندل فعلی باشد.
        try:
            signals = evaluate_all_signals(df_m5_window, df_m15_window)
        except Exception as e:
            print(f"⚠️ Error at idx {i}: {e}")
            i += 1
            continue

        if not signals:
            i += 1
            continue

        # اولویت‌بندی سیگنال‌ها: انتخاب سیگنال با بالاترین اولویت (اول لیست)
        signal = signals[0]

        side = signal["side"]
        entry = float(signal["entry"])
        sl = float(signal["sl"])
        tp = float(signal["tp"])

        # شبیه‌سازی معامله
        result = simulate_trade(df_m5, i, side, sl, tp, entry)

        trades.append({
            "strategy": signal["strategy"],
            "side": side,
            "entry": entry,
            "sl": sl,
            "tp": tp,
            "idx": i,
            "time": str(current_time),
            "grade": signal.get("grade", "?"),
            "rr": signal.get("rr", 0),
            "adx": signal.get("adx", 0),
            "rsi": signal.get("rsi", 0),
            "atr": signal.get("atr", 0),
            **result,
        })

        # پرش به بعد از بسته شدن معامله
        i = result["exit_idx"] + 1

    return trades


# ══════════════════════════════════════════════════════════════
#  محاسبه آمار
# ══════════════════════════════════════════════════════════════
def calculate_stats(trades: list) -> dict:
    if not trades:
        return {
            "total": 0, "wins": 0, "losses": 0, "timeouts": 0,
            "win_rate": 0, "total_pnl": 0, "profit_factor": 0,
            "avg_win": 0, "avg_loss": 0, "best": 0, "worst": 0,
            "max_drawdown": 0,
        }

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


def stats_by_strategy(trades: list) -> dict:
    by_strat = {}
    for t in trades:
        s = t["strategy"]
        by_strat.setdefault(s, []).append(t)
    return {s: calculate_stats(ts) for s, ts in by_strat.items()}


# ══════════════════════════════════════════════════════════════
#  Main
# ══════════════════════════════════════════════════════════════
def main():
    print("=" * 60)
    print("🧪 GoldPro V2 — Full System Backtest")
    print("=" * 60)

    lines = ["🧪 <b>GoldPro V2 — Full System Backtest</b>\n"]
    lines.append(f"📅 {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}\n")

    try:
        # دریافت داده M5 و M15
        print("📥 دریافت داده M5 و M15...")
        df_m5 = fetch_history("5min", outputsize=5000)
        df_m15 = fetch_history("15min", outputsize=5000)

        df_m5 = add_indicators(df_m5)
        df_m15 = add_indicators(df_m15)

        print(f"  M5:  {len(df_m5)} کندل ({df_m5['datetime'].iloc[0]} تا {df_m5['datetime'].iloc[-1]})")
        print(f"  M15: {len(df_m15)} کندل ({df_m15['datetime'].iloc[0]} تا {df_m15['datetime'].iloc[-1]})")

        # اجرای بک‌تست
        print("\n🔍 در حال اجرای بک‌تست کل سیستم...")
        trades = backtest_full_system(df_m5, df_m15)

        if not trades:
            print("❌ هیچ معامله‌ای ثبت نشد.")
            lines.append("❌ هیچ معامله‌ای ثبت نشد.")
        else:
            stats = calculate_stats(trades)
            print("\n📈 نتایج کل سیستم (M5):")
            print(f"  Total Trades:     {stats['total']}")
            print(f"  Wins:             {stats['wins']}  ✅")
            print(f"  Losses:           {stats['losses']}  ❌")
            print(f"  Timeouts:         {stats['timeouts']}  ⏱")
            print(f"  Win Rate:         {stats['win_rate']}%")
            print(f"  Total PnL:        {stats['total_pnl']}")
            print(f"  Profit Factor:    {stats['profit_factor']}")
            print(f"  Avg Win:          {stats['avg_win']}")
            print(f"  Avg Loss:         {stats['avg_loss']}")
            print(f"  Best Trade:       {stats['best']}")
            print(f"  Worst Trade:      {stats['worst']}")
            print(f"  Max Drawdown:     {stats['max_drawdown']}")

            lines.append(f"📊 <b>کل سیستم (M5)</b>")
            lines.append(f"🎯 معاملات: {stats['total']}")
            lines.append(f"✅ برد: {stats['wins']} | ❌ باخت: {stats['losses']} | ⏱ تایم‌اوت: {stats['timeouts']}")
            lines.append(f"💯 Win Rate: <b>{stats['win_rate']}%</b>")
            lines.append(f"💰 PnL: {stats['total_pnl']}")
            lines.append(f"📊 Profit Factor: <b>{stats['profit_factor']}</b>")
            lines.append(f"📉 Max DD: {stats['max_drawdown']}")

            # آمار به تفکیک استراتژی
            print("\n📊 آمار به تفکیک استراتژی:")
            lines.append("\n📊 <b>به تفکیک استراتژی:</b>")

            by_strat = stats_by_strategy(trades)
            for strat, s in sorted(by_strat.items(), key=lambda x: -len(x[1])):
                print(f"  {strat}: {s['wins']}W/{s['losses']}L | WR={s['win_rate']}% | PnL={s['total_pnl']} | PF={s['profit_factor']}")
                lines.append(
                    f"  <b>{strat}</b>: {s['wins']}W/{s['losses']}L | "
                    f"WR={s['win_rate']}% | PnL={s['total_pnl']}"
                )

        print("\n📨 Sending backtest report to Telegram...")
        send_telegram("\n".join(lines))
        print("✅ Done")

    except Exception as e:
        print(f"❌ Error: {e}")
        send_telegram(f"❌ خطا در بک‌تست: {e}")


if __name__ == "__main__":
    main()