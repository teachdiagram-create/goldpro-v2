import pandas as pd
import numpy as np

def detect_liquidity_sweep_signal(df_m5: pd.DataFrame, df_m15: pd.DataFrame) -> dict:
    """
    استراتژی Liquidity Sweep + RSI Divergence
    شکار نقدینگی در سقف/کف سشن‌های لندن و نیویورک + تایید با واگرایی RSI.
    """
    if len(df_m5) < 50 or len(df_m15) < 30:
        return None

    closed_m5 = df_m5.iloc[:-1]
    last_m5 = closed_m5.iloc[-1]
    prev_m5 = closed_m5.iloc[-2]

    price = float(last_m5["close"])
    high = float(last_m5["high"])
    low = float(last_m5["low"])
    rsi_ = float(last_m5["rsi"])
    atr_ = float(last_m5["atr"])
    
    # --- ۱. پیدا کردن محدوده سشن (ساده شده: ۱۰ کندل اخیر به عنوان سقف/کف) ---
    recent_highs = closed_m5["high"].tail(20)
    recent_lows = closed_m5["low"].tail(20)
    session_high = float(recent_highs.max())
    session_low = float(recent_lows.min())

    # --- ۲. شکار نقدینگی (Sweep) ---
    # اگر های کندل قبلی از سقف سشن رد شده ولی قیمت برگشته پایین
    is_bearish_sweep = (float(prev_m5["high"]) > session_high) and (price < session_high)
    # اگر لوی کندل قبلی از کف سشن رد شده ولی قیمت برگشته بالا
    is_bullish_sweep = (float(prev_m5["low"]) < session_low) and (price > session_low)

    # --- ۳. تشخیص واگرایی ساده RSI ---
    # برای سادگی، فقط چک می‌کنیم که RSI در حالت اشباع خرید/فروش باشه و با قیمت همسو نباشه
    is_oversold = rsi_ < 35
    is_overbought = rsi_ > 65

    # --- ۴. منطق ورود ---
    if is_bullish_sweep and is_oversold:
        # سیگنال خرید (شکار نقدینگی پایین + RSI اشباع فروش)
        sl_price = session_low - (0.5 * atr_)
        sl_dist = price - sl_price
        if 1.0 <= sl_dist <= 15.0:
            tp_dist = sl_dist * 2.0
            return {
                "pattern": "liquidity_sweep_buy",
                "strategy": "LIQ_SWEEP",
                "direction": "BUY",
                "entry": round(price, 2),
                "sl": round(sl_price, 2),
                "tp": round(price + tp_dist, 2),
                "sl_distance": round(sl_dist, 2),
                "tp_distance": round(tp_dist, 2),
                "rr": 2.0,
                "grade": "A" # به صورت پیش‌فرض A می‌گیریم، بعدا با کیفیت‌سنج تنظیم میشه
            }

    if is_bearish_sweep and is_overbought:
        # سیگنال فروش (شکار نقدینگی بالا + RSI اشباع خرید)
        sl_price = session_high + (0.5 * atr_)
        sl_dist = sl_price - price
        if 1.0 <= sl_dist <= 15.0:
            tp_dist = sl_dist * 2.0
            return {
                "pattern": "liquidity_sweep_sell",
                "strategy": "LIQ_SWEEP",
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