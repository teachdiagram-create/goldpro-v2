import numpy as np
import pandas as pd


# ══════════════════════════════════════════════════════════════
#  STRATEGY 1: RANGE (RSI Double Top/Bottom + Price Confirmation)
# ══════════════════════════════════════════════════════════════
def detect_double_top_sell(
    rsi: pd.Series,
    df: pd.DataFrame = None,
    lookback: int = 50,
    threshold: float = 70.0,
    max_bars_since_peak: int = 4,
    min_decline: float = 2.0,
):
    """تشخیص الگوی دابل تاپ در RSI برای سیگنال SELL + تأیید قیمت"""
    r = rsi.tail(lookback).to_numpy()
    n = len(r)
    if n < 15:
        return None

    up_crosses = []
    for i in range(1, n):
        if r[i - 1] <= threshold < r[i]:
            up_crosses.append(i)

    if len(up_crosses) < 2:
        return None

    first_up = up_crosses[-2]
    second_up = up_crosses[-1]

    between = r[first_up:second_up]
    if len(between) == 0 or np.min(between) >= threshold:
        return None

    segment = r[second_up:]
    peak_offset = int(np.argmax(segment))
    peak_idx = second_up + peak_offset
    peak_value = float(segment[peak_offset])

    if peak_value < threshold:
        return None

    bars_since_peak = (n - 1) - peak_idx
    if bars_since_peak < 1 or bars_since_peak > max_bars_since_peak:
        return None

    current = float(r[-1])
    if current >= peak_value:
        return None

    if peak_value - current < min_decline:
        return None

    # تأیید قیمت: نزدیک سقف ۵۰ کندل اخیر
    if df is not None and len(df) >= lookback:
        closes = df["close"].tail(lookback)
        recent_max = float(closes.max())
        recent_min = float(closes.min())
        price = float(df["close"].iloc[-1])
        span = recent_max - recent_min
        if span > 0 and (recent_max - price) / span > 0.4:
            return None

    return {
        "pattern": "double_top",
        "strategy": "RANGE",
        "peak1_value": round(float(np.max(r[first_up:second_up])), 2),
        "peak2_value": round(peak_value, 2),
        "current_rsi": round(current, 2),
        "bars_since_peak": bars_since_peak,
    }


def detect_double_bottom_buy(
    rsi: pd.Series,
    df: pd.DataFrame = None,
    lookback: int = 50,
    threshold: float = 30.0,
    max_bars_since_trough: int = 4,
    min_rise: float = 2.0,
):
    """تشخیص الگوی دابل باتم در RSI برای سیگنال BUY + تأیید قیمت"""
    r = rsi.tail(lookback).to_numpy()
    n = len(r)
    if n < 15:
        return None

    down_crosses = []
    for i in range(1, n):
        if r[i - 1] >= threshold > r[i]:
            down_crosses.append(i)

    if len(down_crosses) < 2:
        return None

    first_down = down_crosses[-2]
    second_down = down_crosses[-1]

    between = r[first_down:second_down]
    if len(between) == 0 or np.max(between) <= threshold:
        return None

    segment = r[second_down:]
    trough_offset = int(np.argmin(segment))
    trough_idx = second_down + trough_offset
    trough_value = float(segment[trough_offset])

    if trough_value > threshold:
        return None

    bars_since_trough = (n - 1) - trough_idx
    if bars_since_trough < 1 or bars_since_trough > max_bars_since_trough:
        return None

    current = float(r[-1])
    if current <= trough_value:
        return None

    if current - trough_value < min_rise:
        return None

    # تأیید قیمت: نزدیک کف ۵۰ کندل اخیر
    if df is not None and len(df) >= lookback:
        closes = df["close"].tail(lookback)
        recent_max = float(closes.max())
        recent_min = float(closes.min())
        price = float(df["close"].iloc[-1])
        span = recent_max - recent_min
        if span > 0 and (price - recent_min) / span > 0.4:
            return None

    return {
        "pattern": "double_bottom",
        "strategy": "RANGE",
        "trough1_value": round(float(np.min(r[first_down:second_down])), 2),
        "trough2_value": round(trough_value, 2),
        "current_rsi": round(current, 2),
        "bars_since_trough": bars_since_trough,
    }


# ══════════════════════════════════════════════════════════════
#  STRATEGY 2: TREND (EMA Cross + MACD + Slope + Candle + M15)
# ══════════════════════════════════════════════════════════════
def detect_trend_signal(df: pd.DataFrame, df_m15: pd.DataFrame = None):
    """
    استراتژی روندی (بهبود یافته):
    - کراس EMA + MACD در جهت
    - تأیید شیب EMA (۲ کندل اخیر)
    - تأیید بدنه کندل > 0.4 ATR
    - هم‌جهتی با M15 (اختیاری)
    """
    if len(df) < 55:
        return None

    last = df.iloc[-1]
    prev = df.iloc[-2]
    prev2 = df.iloc[-3]

    cross_up = (prev["ema_fast"] <= prev["ema_slow"]) and (last["ema_fast"] > last["ema_slow"])
    cross_down = (prev["ema_fast"] >= prev["ema_slow"]) and (last["ema_fast"] < last["ema_slow"])

    if not (cross_up or cross_down):
        return None

    # تأیید شیب EMA_fast
    slope_up = (last["ema_fast"] > prev["ema_fast"]) and (prev["ema_fast"] > prev2["ema_fast"])
    slope_down = (last["ema_fast"] < prev["ema_fast"]) and (prev["ema_fast"] < prev2["ema_fast"])

    # تأیید بدنه کندل
    body = abs(float(last["close"]) - float(last["open"]))
    atr_ = float(last["atr"]) if "atr" in last else 0.0
    body_ok = (body > 0.4 * atr_) if atr_ > 0 else True

    # هم‌جهتی با M15
    m15_bullish = True
    m15_bearish = True
    if df_m15 is not None and len(df_m15) >= 200:
        from src.indicators import ema
        ema200_m15 = float(ema(df_m15["close"], 200).iloc[-1])
        price_m15 = float(df_m15["close"].iloc[-1])
        m15_bullish = price_m15 > ema200_m15
        m15_bearish = price_m15 < ema200_m15

    if cross_up and slope_up and body_ok and m15_bullish and last["macd"] > last["macd_signal"]:
        return {
            "pattern": "trend_ema_cross",
            "strategy": "TREND",
            "direction": "BUY",
            "ema_fast": round(float(last["ema_fast"]), 2),
            "ema_slow": round(float(last["ema_slow"]), 2),
            "macd_hist": round(float(last["macd_hist"]), 2),
        }

    if cross_down and slope_down and body_ok and m15_bearish and last["macd"] < last["macd_signal"]:
        return {
            "pattern": "trend_ema_cross",
            "strategy": "TREND",
            "direction": "SELL",
            "ema_fast": round(float(last["ema_fast"]), 2),
            "ema_slow": round(float(last["ema_slow"]), 2),
            "macd_hist": round(float(last["macd_hist"]), 2),
        }

    return None


# ══════════════════════════════════════════════════════════════
#  DIVERGENCE FILTER (بهبود یافته)
# ══════════════════════════════════════════════════════════════
def check_divergence(df: pd.DataFrame, side: str) -> bool:
    """
    چک کردن واگرایی بین قیمت و RSI در یک پنجره پویا (۳۰ کندل اخیر).
    - side == "SELL": واگرایی نزولی
    - side == "BUY": واگرایی صعودی
    """
    if len(df) < 30:
        return False

    recent = df.tail(30)
    rsi = recent["rsi"].to_numpy()
    close = recent["close"].to_numpy()

    half = len(recent) // 2
    first_rsi = rsi[:half]
    first_close = close[:half]
    last_rsi = rsi[half:]
    last_close = close[half:]

    if side == "SELL":
        prev_high_rsi = float(np.max(first_rsi))
        prev_high_close = float(np.max(first_close))
        cur_high_rsi = float(np.max(last_rsi))
        cur_high_close = float(np.max(last_close))

        if cur_high_rsi > prev_high_rsi and cur_high_close < prev_high_close:
            return True

    elif side == "BUY":
        prev_low_rsi = float(np.min(first_rsi))
        prev_low_close = float(np.min(first_close))
        cur_low_rsi = float(np.min(last_rsi))
        cur_low_close = float(np.min(last_close))

        if cur_low_rsi < prev_low_rsi and cur_low_close > prev_low_close:
            return True

    return False