import pandas as pd
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo


def _to_ny_time(dt):
    """تبدیل datetime به وقت نیویورک با مدیریت DST"""
    if isinstance(dt, str):
        dt = datetime.fromisoformat(dt.replace(" ", "T"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.astimezone(ZoneInfo("America/New_York"))


def detect_ny_breakout_signal(df_m5: pd.DataFrame) -> dict:
    """
    استراتژی NY Open Range Breakout (ORB) - نسخه بهینه‌شده:
    - رنج: 9:30 تا 9:45 (15 دقیقه اول)
    - بریک‌اوت: 9:45 تا 10:30 (45 دقیقه بعد)
    - DST با ZoneInfo
    - اصلاح باگ شرط زمانی
    - استفاده از ATR دیتافریم (نه محاسبه مجدد)
    - تأیید جهت با EMA50 در M5
    """
    if len(df_m5) < 20:
        return None

    closed = df_m5.iloc[:-1]
    if len(closed) < 10:
        return None

    last_candle = closed.iloc[-1]

    # تبدیل زمان کندل آخر به وقت نیویورک
    dt_ny = _to_ny_time(last_candle["datetime"])
    ny_hour = dt_ny.hour
    ny_min = dt_ny.minute

    # 🚨 اصلاح باگ: بازه بریک‌اوت 9:45 تا 10:30
    in_breakout_window = (
        (ny_hour == 9 and ny_min >= 45)
        or (ny_hour == 10 and ny_min <= 30)
    )
    if not in_breakout_window:
        return None

    # پیدا کردن رنج از 9:30 تا 9:45 (فیلتر برداری برای سرعت)
    range_candles = []
    # فقط ۳۰ کندل آخر را بررسی می‌کنیم (کافی است برای پیدا کردن 9:30-9:45)
    for idx in range(max(0, len(closed) - 30), len(closed)):
        row = closed.iloc[idx]
        row_ny = _to_ny_time(row["datetime"])
        if row_ny.hour == 9 and 30 <= row_ny.minute < 45:
            range_candles.append(row)

    if not range_candles:
        return None

    range_high = max([float(c["high"]) for c in range_candles])
    range_low = min([float(c["low"]) for c in range_candles])
    range_size = range_high - range_low

    if range_size < 1.0 or range_size > 15.0:
        return None

    candle_high = float(last_candle["high"])
    candle_low = float(last_candle["low"])
    candle_open = float(last_candle["open"])
    candle_close = float(last_candle["close"])

    body = abs(candle_close - candle_open)
    total_range = candle_high - candle_low

    if total_range <= 0:
        return None

    body_ratio = body / total_range
    if body_ratio < 0.5:  # 🔧 کاهش از 0.6 به 0.5
        return None

    # استفاده از ATR دیتافریم (اگر موجود باشد)
    if "atr" in last_candle:
        atr_ = float(last_candle["atr"])
    else:
        # fallback: محاسبه ATR 5 کندل اخیر
        recent = closed.tail(6)
        tr_list = []
        for i in range(1, len(recent)):
            h = float(recent.iloc[i]["high"])
            l = float(recent.iloc[i]["low"])
            pc = float(recent.iloc[i - 1]["close"])
            tr = max(h - l, abs(h - pc), abs(l - pc))
            tr_list.append(tr)
        atr_ = sum(tr_list) / len(tr_list) if tr_list else 0.0

    if atr_ <= 0 or body < 0.8 * atr_:  # 🔧 تأیید بدنه نسبت به ATR
        return None

    # تأیید جهت با EMA50 در M5 (اگر موجود باشد)
    ema50_m5 = float(last_candle["ema_slow"]) if "ema_slow" in last_candle else None

    # ─── BUY ───
    if candle_close > range_high and candle_close > candle_open:
        if ema50_m5 is not None and candle_close < ema50_m5:
            return None  # قیمت زیر EMA50 → سیگنال ضعیف
        return {
            "pattern": "ny_orb_breakout_buy",
            "strategy": "NY_BREAKOUT",
            "direction": "BUY",
            "entry": round(candle_close, 2),
            "sl_candle_low": round(candle_low, 2),
            "range_high": round(range_high, 2),
            "range_low": round(range_low, 2),
            "candle_high": round(candle_high, 2),
        }

    # ─── SELL ───
    if candle_close < range_low and candle_close < candle_open:
        if ema50_m5 is not None and candle_close > ema50_m5:
            return None  # قیمت بالای EMA50 → سیگنال ضعیف
        return {
            "pattern": "ny_orb_breakout_sell",
            "strategy": "NY_BREAKOUT",
            "direction": "SELL",
            "entry": round(candle_close, 2),
            "sl_candle_high": round(candle_high, 2),
            "range_high": round(range_high, 2),
            "range_low": round(range_low, 2),
            "candle_low": round(candle_low, 2),
        }

    return None