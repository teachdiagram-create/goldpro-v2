import pandas as pd
import numpy as np


def detect_liquidity_sweep_signal(df_m5: pd.DataFrame, df_m15: pd.DataFrame) -> dict:
    """
    استراتژی Liquidity Sweep (نسخه بهینه‌شده):
    - سقف/کف سشن از کندل‌های قبل از کندل Sweep (نه شامل خودش)
    - تأیید کندل برگشتی (Rejection candle)
    - واگرایی واقعی RSI (مقایسه دو اکسترمم)
    - هم‌جهتی با EMA200 در M15
    - SL زیر سایه کندل Sweep (نه صرفاً session_low)
    - R/R بهبود یافته (2.2)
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
    prev_rsi = float(prev_m5["rsi"])

    # ─── ۱. سقف/کف سشن از کندل‌های قبل از کندل Sweep (iloc[-22:-2]) ───
    # یعنی ۲۰ کندل قبل از کندل قبلی، تا خود کندل Sweep در محاسبه نباشد
    if len(closed_m5) < 22:
        return None

    session_window = closed_m5.iloc[-22:-2]
    session_high = float(session_window["high"].max())
    session_low = float(session_window["low"].min())

    # ─── ۲. شکار نقدینگی واقعی (Sweep) ───
    # سایه کندل قبلی از سقف/کف رد شده باشد ولی Close برگشته
    is_bearish_sweep = (prev_high > session_high) and (price < session_high)
    is_bullish_sweep = (prev_low < session_low) and (price > session_low)

    # ─── ۳. تأیید کندل برگشتی ───
    candle_range = high - low if (high - low) > 0 else 1e-9
    upper_wick = high - max(price, open_price)
    lower_wick = min(price, open_price) - low

    # کندل نزولی با سایه بالایی بلند (برای SELL)
    bearish_rejection = (
        price < open_price
        and upper_wick > 0.3 * candle_range
        and (high - price) > 0.5 * candle_range
    )
    # کندل صعودی با سایه پایینی بلند (برای BUY)
    bullish_rejection = (
        price > open_price
        and lower_wick > 0.3 * candle_range
        and (price - low) > 0.5 * candle_range
    )

    # ─── ۴. واگرایی RSI واقعی ───
    # مقایسه RSI کندل فعلی با RSI کندل قبلی و چند کندل قبل‌تر
    # برای BUY: RSI کندل فعلی پایین‌تر از RSI قبلی نباشد (تأیید برگشت)
    # برای SELL: RSI کندل فعلی بالاتر از RSI قبلی نباشد
    def _check_divergence(direction: str) -> bool:
        # پنجره ۲۰ کندلی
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
        else:  # BUY
            return (
                float(np.min(last_rsi)) < float(np.min(first_rsi))
                and float(np.min(last_close)) > float(np.min(first_close))
            )

    # ─── ۵. هم‌جهتی با M15 (اختیاری) ───
    m15_bullish = True
    m15_bearish = True
    if len(df_m15) >= 200:
        from src.indicators import ema
        ema200_m15 = float(ema(df_m15["close"], 200).iloc[-1])
        price_m15 = float(df_m15["close"].iloc[-1])
        m15_bullish = price_m15 > ema200_m15
        m15_bearish = price_m15 < ema200_m15

    # ─── ۶. منطق ورود BUY ───
    if (
        is_bullish_sweep
        and bullish_rejection
        and rsi_ < 45  # RSI در ناحیه پایین (نه الزاماً زیر ۳۵)
        and _check_divergence("BUY")
        and m15_bullish
    ):
        # SL زیر سایه کندل Sweep (کمی پایین‌تر از min(prev_low, session_low))
        sl_price = min(prev_low, session_low) - (0.3 * atr_)
        sl_dist = price - sl_price
        if 1.0 <= sl_dist <= 15.0:
            tp_dist = sl_dist * 2.2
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
                "grade": "A",
            }

    # ─── ۷. منطق ورود SELL ───
    if (
        is_bearish_sweep
        and bearish_rejection
        and rsi_ > 55  # RSI در ناحیه بالا
        and _check_divergence("SELL")
        and m15_bearish
    ):
        sl_price = max(prev_high, session_high) + (0.3 * atr_)
        sl_dist = sl_price - price
        if 1.0 <= sl_dist <= 15.0:
            tp_dist = sl_dist * 2.2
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
                "grade": "A",
            }

    return None