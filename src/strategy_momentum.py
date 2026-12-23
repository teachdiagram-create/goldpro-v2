import pandas as pd
import numpy as np


def detect_momentum_signal(df_m5: pd.DataFrame, df_m15: pd.DataFrame) -> dict:
    """
    استراتژی Momentum (نسخه بهینه‌شده):
    - کراس EMA با تأیید شیب و بدنه کندل
    - هم‌جهتی با M15 (EMA200)
    - RSI با آستانه سخت‌گیرانه‌تر و مومنتوم
    - ATR داینامیک (نسبت به میانه اخیر)
    - R/R بهبود یافته (2.2)
    """
    if len(df_m5) < 60 or len(df_m15) < 60:
        return None

    closed_m5 = df_m5.iloc[:-1]
    last_m5 = closed_m5.iloc[-1]
    prev_m5 = closed_m5.iloc[-2]
    prev2_m5 = closed_m5.iloc[-3]

    price = float(last_m5["close"])
    open_price = float(last_m5["open"])
    high = float(last_m5["high"])
    low = float(last_m5["low"])
    body = abs(price - open_price)
    candle_range = high - low if (high - low) > 0 else 1e-9

    ema_fast = float(last_m5["ema_fast"])
    ema_slow = float(last_m5["ema_slow"])
    prev_ema_fast = float(prev_m5["ema_fast"])
    prev_ema_slow = float(prev_m5["ema_slow"])
    rsi_ = float(last_m5["rsi"])
    prev_rsi = float(prev_m5["rsi"])
    atr_ = float(last_m5["atr"])

    # میانه ATR 20 کندل اخیر برای داینامیک کردن فیلتر نوسان
    atr_median = float(closed_m5["atr"].tail(20).median())
    atr_ok = atr_ > max(0.5, 0.8 * atr_median)  # حداقل ۸۰٪ میانه ATR

    # --- ۱. کراس EMA + شیب EMA (تأیید مومنتوم واقعی) ---
    cross_up = (prev_ema_fast <= prev_ema_slow) and (ema_fast > ema_slow)
    cross_down = (prev_ema_fast >= prev_ema_slow) and (ema_fast < ema_slow)

    # شیب EMA_fast: در ۲ کندل اخیر صعودی/نزولی
    slope_up = ema_fast > prev_ema_fast > float(prev2_m5["ema_fast"])
    slope_down = ema_fast < prev_ema_fast < float(prev2_m5["ema_fast"])

    # --- ۲. هم‌جهتی با تایم‌فریم بالاتر M15 ---
    closed_m15 = df_m15.iloc[:-1]
    last_m15 = closed_m15.iloc[-1]
    price_m15 = float(last_m15["close"])
    if len(closed_m15) >= 200:
        from src.indicators import ema
        ema200_m15 = float(ema(closed_m15["close"], 200).iloc[-1])
    else:
        ema200_m15 = float(last_m15["ema_slow"]) if "ema_slow" in last_m15 else price_m15

    m15_bullish = price_m15 > ema200_m15
    m15_bearish = price_m15 < ema200_m15

    # --- ۳. فیلتر RSI و مومنتوم کندل ---
    # خرید: RSI بین 55 تا 75 (نه اشباع خرید شدید) و صعودی
    is_bullish_momentum = (55 < rsi_ < 75) and (rsi_ > prev_rsi)
    # فروش: RSI بین 25 تا 45 و نزولی
    is_bearish_momentum = (25 < rsi_ < 45) and (rsi_ < prev_rsi)

    # تأیید کندل: بدنه > 0.4 ATR و Close در جهت
    bullish_candle_ok = (price > open_price) and (body > 0.4 * atr_) and ((price - low) > 0.5 * candle_range)
    bearish_candle_ok = (price < open_price) and (body > 0.4 * atr_) and ((high - price) > 0.5 * candle_range)

    # --- ۴. منطق ورود BUY ---
    if cross_up and slope_up and m15_bullish and is_bullish_momentum and bullish_candle_ok and atr_ok:
        sl_price = price - (1.8 * atr_)
        sl_dist = price - sl_price
        if 1.0 <= sl_dist <= 15.0:
            tp_dist = sl_dist * 2.2
            return {
                "pattern": "momentum_buy",
                "strategy": "MOMENTUM",
                "direction": "BUY",
                "entry": round(price, 2),
                "sl": round(sl_price, 2),
                "tp": round(price + tp_dist, 2),
                "sl_distance": round(sl_dist, 2),
                "tp_distance": round(tp_dist, 2),
                "rr": 2.2,
                "grade": "A",
            }

    # --- ۵. منطق ورود SELL ---
    if cross_down and slope_down and m15_bearish and is_bearish_momentum and bearish_candle_ok and atr_ok:
        sl_price = price + (1.8 * atr_)
        sl_dist = sl_price - price
        if 1.0 <= sl_dist <= 15.0:
            tp_dist = sl_dist * 2.2
            return {
                "pattern": "momentum_sell",
                "strategy": "MOMENTUM",
                "direction": "SELL",
                "entry": round(price, 2),
                "sl": round(sl_price, 2),
                "tp": round(price - tp_dist, 2),
                "sl_distance": round(sl_dist, 2),
                "tp_distance": round(tp_dist, 2),
                "rr": 2.2,
                "grade": "A",
            }

    return None