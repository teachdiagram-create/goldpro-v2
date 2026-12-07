import pandas as pd
import numpy as np

def detect_momentum_signal(df_m5: pd.DataFrame, df_m15: pd.DataFrame) -> dict:
    """
    استراتژی Momentum + EMA + ATR
    تشخیص مومنتوم قوی با کراس EMA و تایید با RSI و ATR.
    """
    if len(df_m5) < 50 or len(df_m15) < 30:
        return None

    closed_m5 = df_m5.iloc[:-1]
    last_m5 = closed_m5.iloc[-1]
    prev_m5 = closed_m5.iloc[-2]

    price = float(last_m5["close"])
    ema_fast = float(last_m5["ema_fast"])
    ema_slow = float(last_m5["ema_slow"])
    prev_ema_fast = float(prev_m5["ema_fast"])
    prev_ema_slow = float(prev_m5["ema_slow"])
    rsi_ = float(last_m5["rsi"])
    atr_ = float(last_m5["atr"])
    
    # --- ۱. تشخیص کراس EMA ---
    cross_up = (prev_ema_fast <= prev_ema_slow) and (ema_fast > ema_slow)
    cross_down = (prev_ema_fast >= prev_ema_slow) and (ema_fast < ema_slow)

    # --- ۲. فیلتر مومنتوم با RSI و ATR ---
    # برای خرید: RSI بالای 50 و ATR کافی باشه
    is_bullish_momentum = (rsi_ > 50) and (atr_ > 0.5)
    # برای فروش: RSI زیر 50 و ATR کافی باشه
    is_bearish_momentum = (rsi_ < 50) and (atr_ > 0.5)

    # --- ۳. منطق ورود ---
    if cross_up and is_bullish_momentum:
        sl_price = price - (1.5 * atr_)
        sl_dist = price - sl_price
        if 1.0 <= sl_dist <= 15.0:
            tp_dist = sl_dist * 2.0
            return {
                "pattern": "momentum_buy",
                "strategy": "MOMENTUM",
                "direction": "BUY",
                "entry": round(price, 2),
                "sl": round(sl_price, 2),
                "tp": round(price + tp_dist, 2),
                "sl_distance": round(sl_dist, 2),
                "tp_distance": round(tp_dist, 2),
                "rr": 2.0,
                "grade": "A"
            }

    if cross_down and is_bearish_momentum:
        sl_price = price + (1.5 * atr_)
        sl_dist = sl_price - price
        if 1.0 <= sl_dist <= 15.0:
            tp_dist = sl_dist * 2.0
            return {
                "pattern": "momentum_sell",
                "strategy": "MOMENTUM",
                "direction": "SELL",
                "entry": round(price, 2),
                "sl": round(sl_price, 2),
                "tp": round(price - tp_dist, 2),
                "sl_distance": round(sl_dist, 2),
                "tp_distance": round(tp_dist, 2),
                "rr": 2.0,
                "grade": "A"
            }

    return None