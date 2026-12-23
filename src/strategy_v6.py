import pandas as pd
import numpy as np
from src.indicators import ema


def detect_market_structure(df: pd.DataFrame, lookback: int = 30) -> dict:
    """
    تشخیص ساختار بازار (سقف و کف‌های اخیر) برای تعیین جهت.
    - lookback پیش‌فرض به ۳۰ افزایش یافت تا ساختار کامل‌تر دیده شود.
    """
    if len(df) < lookback + 5:
        return {
            "trend": "NONE",
            "last_swing_high": None,
            "last_swing_low": None,
            "prev_swing_high": None,
            "prev_swing_low": None,
        }

    recent = df.tail(lookback)
    highs = recent["high"].values
    lows = recent["low"].values

    swing_highs = []
    swing_lows = []
    for i in range(1, len(highs) - 1):
        if highs[i] > highs[i - 1] and highs[i] > highs[i + 1]:
            swing_highs.append((i, highs[i]))
        if lows[i] < lows[i - 1] and lows[i] < lows[i + 1]:
            swing_lows.append((i, lows[i]))

    if len(swing_highs) < 2 or len(swing_lows) < 2:
        return {
            "trend": "NONE",
            "last_swing_high": None,
            "last_swing_low": None,
            "prev_swing_high": None,
            "prev_swing_low": None,
        }

    last_high = swing_highs[-1][1]
    prev_high = swing_highs[-2][1]
    last_low = swing_lows[-1][1]
    prev_low = swing_lows[-2][1]

    if last_high > prev_high and last_low > prev_low:
        trend = "UP"
    elif last_high < prev_high and last_low < prev_low:
        trend = "DOWN"
    else:
        trend = "NONE"

    return {
        "trend": trend,
        "last_swing_high": round(float(last_high), 2),
        "last_swing_low": round(float(last_low), 2),
        "prev_swing_high": round(float(prev_high), 2),
        "prev_swing_low": round(float(prev_low), 2),
    }


def detect_v6_signal(df_m5: pd.DataFrame, df_m15: pd.DataFrame) -> dict:
    """
    استراتژی V6 (نسخه بهینه‌شده): Structure + EMA + ATR + BOS Confirmation.
    - ساختار M15 با lookback=30
    - تأیید BOS با Close و بدنه کندل
    - تأیید شیب EMA50 در M5
    - فیلتر فاصله از EMA (1.5 ATR)
    - فیلتر ADX برای بازارهای خنثی
    """
    if len(df_m15) < 60 or len(df_m5) < 30:
        return None

    # ─── ۱. فیلتر جهت در M15 ───
    closed_m15 = df_m15.iloc[:-1]
    last_m15 = closed_m15.iloc[-1]
    price_m15 = float(last_m15["close"])

    ema50_m15 = float(last_m15["ema_slow"]) if "ema_slow" in last_m15 else price_m15

    # محاسبه EMA200 واقعی
    if len(closed_m15) >= 200:
        ema200_series = ema(closed_m15["close"], 200)
        ema200_m15 = float(ema200_series.iloc[-1])
    elif len(closed_m15) >= 100:
        ema100_series = ema(closed_m15["close"], 100)
        ema200_m15 = float(ema100_series.iloc[-1])
    else:
        ema200_m15 = ema50_m15

    structure = detect_market_structure(closed_m15, lookback=30)

    # ─── ۲. فیلتر جهت و ADX در M5 ───
    closed_m5 = df_m5.iloc[:-1]
    current_m5 = closed_m5.iloc[-1]
    prev_m5 = closed_m5.iloc[-2]

    price = float(current_m5["close"])
    open_price = float(current_m5["open"])
    high = float(current_m5["high"])
    low = float(current_m5["low"])
    atr_ = float(current_m5["atr"])
    adx_ = float(current_m5["adx"]) if "adx" in current_m5 else 0.0

    ema50_m5 = float(current_m5["ema_slow"]) if "ema_slow" in current_m5 else price
    prev_ema50_m5 = float(prev_m5["ema_slow"]) if "ema_slow" in prev_m5 else ema50_m5

    # فیلتر ADX: در بازارهای خیلی خنثی سیگنال نده
    if adx_ < 18:
        return None

    # شیب EMA50 در M5
    ema_slope_up = ema50_m5 > prev_ema50_m5
    ema_slope_down = ema50_m5 < prev_ema50_m5

    # ─── ۳. تشخیص BOS در M5 ───
    if len(closed_m5) >= 11:
        previous_candles = closed_m5.iloc[-11:-1]
        local_high = float(max(previous_candles["high"].values))
        local_low = float(min(previous_candles["low"].values))
    else:
        return None

    body = abs(price - open_price)
    candle_range = high - low if (high - low) > 0 else 1e-9

    # تأیید BOS صعودی: Close بالای local_high + بدنه > 0.3 ATR + Close در نیمه بالا
    bos_up = (
        price > local_high
        and body > 0.3 * atr_
        and (price - low) > 0.5 * candle_range
    )

    # تأیید BOS نزولی: Close زیر local_low + بدنه > 0.3 ATR + Close در نیمه پایین
    bos_down = (
        price < local_low
        and body > 0.3 * atr_
        and (high - price) > 0.5 * candle_range
    )

    # ─── ۴. تصمیم‌گیری BUY ───
    if (
        ema50_m15 > ema200_m15
        and structure["trend"] == "UP"
        and price > ema50_m5
        and price_m15 > ema50_m15
        and bos_up
        and ema_slope_up
    ):
        distance_from_ema = abs(price - ema50_m5)
        if distance_from_ema > 1.5 * atr_:
            return None

        return {
            "pattern": "v6_structure_buy",
            "strategy": "V6_STRUCTURE",
            "direction": "BUY",
            "ema50_m15": round(ema50_m15, 2),
            "ema200_m15": round(ema200_m15, 2),
            "structure_trend": structure["trend"],
            "local_high": round(local_high, 2),
            "local_low": round(local_low, 2),
        }

    # ─── ۵. تصمیم‌گیری SELL ───
    if (
        ema50_m15 < ema200_m15
        and structure["trend"] == "DOWN"
        and price < ema50_m5
        and price_m15 < ema50_m15
        and bos_down
        and ema_slope_down
    ):
        distance_from_ema = abs(price - ema50_m5)
        if distance_from_ema > 1.5 * atr_:
            return None

        return {
            "pattern": "v6_structure_sell",
            "strategy": "V6_STRUCTURE",
            "direction": "SELL",
            "ema50_m15": round(ema50_m15, 2),
            "ema200_m15": round(ema200_m15, 2),
            "structure_trend": structure["trend"],
            "local_high": round(local_high, 2),
            "local_low": round(local_low, 2),
        }

    return None