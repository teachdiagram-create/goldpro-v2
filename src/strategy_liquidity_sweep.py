import pandas as pd
import numpy as np


def detect_liquidity_sweep_signal(df_m5: pd.DataFrame, df_m15: pd.DataFrame) -> dict:
    """
    استراتژی Liquidity Sweep (نسخه تسهیل‌شده):
    - session_high/low از ۳۰ کندل قبل از Sweep
    - تأیید کندل برگشتی
    - واگرایی RSI اختیاری (فقط به عنوان تأیید اضافی)
    - هم‌جهتی M15 حذف شد
    - RSI آستانه ساده‌تر (BUY < 50, SELL > 50)
    """
    if len(df_m5) < 50 or len(df_m15) < 60:
        return None

    closed_m5 = df_m5.iloc[:-1]
    last_m5 = closed_m5.iloc[-1]
    prev_m5 = closed_m5.iloc[-2]

    price = float(last_m5["close"])
    open_price = float(last_m5["open"])
    high = float(last_m5["high"])
    low = float(last_m5["low"])
    rsi_ = float(last_m5["rsi"])
    atr_ = float(last_m5["atr"])

    prev_high = float(prev_m5["high"])
    prev_low = float(prev_m5["low"])

    # سقف/کف سشن از ۳۰ کندل قبل از کندل Sweep
    if len(closed_m5) < 32:
        return None

    session_window = closed_m5.iloc[-32:-2]
    session_high = float(session_window["high"].max())
    session_low = float(session_window["low"].min())

    # شکار نقدینگی
    is_bearish_sweep = (prev_high > session_high) and (price < session_high)
    is_bullish_sweep = (prev_low < session_low) and (price > session_low)

    # تأیید کندل برگشتی
    candle_range = high - low if (high - low) > 0 else 1e-9
    upper_wick = high - max(price, open_price)
    lower_wick = min(price, open_price) - low

    bearish_rejection = (
        price < open_price
        and upper_wick > 0.25 * candle_range
        and (high - price) > 0.5 * candle_range
    )
    bullish_rejection = (
        price > open_price
        and lower_wick > 0.25 * candle_range
        and (price - low) > 0.5 * candle_range
    )

    # واگرایی RSI (اختیاری)
    def _check_divergence(direction: str) -> bool:
        recent_rsi = closed_m5["rsi"].tail(20).values
        recent_close = closed_m5["close"].tail(20).values
        if len(recent_rsi) < 10:
            return False

        half = len(recent_rsi) // 2
        first_rsi = recent_rsi[:half]
        first_close = recent_close[:half]
        last_rsi = recent_rsi[half:]
        last_close = recent_close[half:]

        if direction == "SELL":
            return (
                float(np.max(last_rsi)) > float(np.max(first_rsi))
                and float(np.max(last_close)) < float(np.max(first_close))
            )
        else:
            return (
                float(np.min(last_rsi)) < float(np.min(first_rsi))
                and float(np.min(last_close)) > float(np.min(first_close))
            )

    # ─── BUY ───
    if (
        is_bullish_sweep
        and bullish_rejection
        and rsi_ < 50
    ):
        sl_price = min(prev_low, session_low) - (0.3 * atr_)
        sl_dist = price - sl_price
        if 1.0 <= sl_dist <= 15.0:
            tp_dist = sl_dist * 2.2
            # اگر واگرایی تایید کند، RR را کمی بهتر می‌کنیم
            has_div = _check_divergence("BUY")
            return {
                "pattern": "liquidity_sweep_buy",
                "strategy": "LIQ_SWEEP",
                "direction": "BUY",
                "entry": round(price, 2),
                "sl": round(sl_price, 2),
                "tp": round(price + tp_dist, 2),
                "sl_distance": round(sl_dist, 2),
                "tp_distance": round(tp_dist, 2),
                "rr": round(tp_dist / sl_dist, 2),
                "grade": "A" if has_div else "B",
                "divergence": has_div,
            }

    # ─── SELL ───
    if (
        is_bearish_sweep
        and bearish_rejection
        and rsi_ > 50
    ):
        sl_price = max(prev_high, session_high) + (0.3 * atr_)
        sl_dist = sl_price - price
        if 1.0 <= sl_dist <= 15.0:
            tp_dist = sl_dist * 2.2
            has_div = _check_divergence("SELL")
            return {
                "pattern": "liquidity_sweep_sell",
                "strategy": "LIQ_SWEEP",
                "direction": "SELL",
                "entry": round(price, 2),
                "sl": round(sl_price, 2),
                "tp": round(price - tp_dist, 2),
                "sl_distance": round(sl_dist, 2),
                "tp_distance": round(tp_dist, 2),
                "rr": round(tp_dist / sl_dist, 2),
                "grade": "A" if has_div else "B",
                "divergence": has_div,
            }

    return None