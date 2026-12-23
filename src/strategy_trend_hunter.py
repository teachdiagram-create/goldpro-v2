import pandas as pd


def detect_trend_hunter_signal(df_m5: pd.DataFrame, df_m15: pd.DataFrame) -> dict:
    """
    استراتژی Trend Hunter (نسخه بهینه‌شده): شکار روندهای قوی با پولبک به EMA.
    تغییرات: ADX>25 و صعودی، هم‌جهتی M5/M15، پولبک سخت‌گیرانه‌تر، تأیید کندل.
    """
    if len(df_m15) < 60 or len(df_m5) < 30:
        return None

    closed_m15 = df_m15.iloc[:-1]
    last_m15 = closed_m15.iloc[-1]
    prev_m15 = closed_m15.iloc[-2]
    price_m15 = float(last_m15["close"])
    adx_m15 = float(last_m15["adx"])
    prev_adx_m15 = float(prev_m15["adx"]) if "adx" in prev_m15 else adx_m15
    ema50_m15 = float(last_m15["ema_slow"]) if "ema_slow" in last_m15 else price_m15

    if len(closed_m15) >= 200:
        from src.indicators import ema
        ema200_m15 = float(ema(closed_m15["close"], 200).iloc[-1])
    else:
        ema200_m15 = ema50_m15

    closed_m5 = df_m5.iloc[:-1]
    last_m5 = closed_m5.iloc[-1]
    prev_m5 = closed_m5.iloc[-2]
    prev2_m5 = closed_m5.iloc[-3]

    price = float(last_m5["close"])
    open_price = float(last_m5["open"])
    high = float(last_m5["high"])
    low = float(last_m5["low"])
    atr_ = float(last_m5["atr"])

    ema20_m5 = float(last_m5["ema_fast"]) if "ema_fast" in last_m5 else price
    prev_close = float(prev_m5["close"])
    prev_open = float(prev_m5["open"])
    prev_body = abs(prev_close - prev_open)
    prev_bullish = prev_close > prev_open
    prev_bearish = prev_close < prev_open

    # فیلتر ADX: بالای 25 و در حال افزایش (روند در حال قدرت گرفتن)
    adx_ok = adx_m15 > 25 and adx_m15 > prev_adx_m15

    # شرط روند نزولی در M15
    if adx_ok and price_m15 < ema200_m15:
        distance_to_ema20 = abs(prev_close - float(prev_m5["ema_fast"]))

        is_bearish = price < open_price
        body_size = abs(open_price - price)
        # تأیید: Close در نیمه پایینی کندل (فشار فروش)
        close_in_lower_half = (price - low) < 0.5 * (high - low)

        # پولبک: فاصله بین 0.3 تا 1.2 ATR از EMA20 و کندل قبلی هم نزولی یا اصلاحی
        pullback_ok = 0.3 * atr_ < distance_to_ema20 < 1.2 * atr_
        # تأیید مومنتوم: بدنه کندل سیگنال از بدنه قبلی بزرگتر یا کندل قبلی هم‌جهت
        momentum_ok = body_size > 0.45 * atr_ and (body_size > prev_body or prev_bearish)
        # هم‌جهتی M5: قیمت زیر EMA20 در M5
        m5_below_ema = price < ema20_m5

        if is_bearish and close_in_lower_half and pullback_ok and momentum_ok and m5_below_ema:
            sl_price = high + (0.7 * atr_)
            sl_dist = sl_price - price
            if 1.0 <= sl_dist <= 15.0:
                tp_dist = sl_dist * 2.2
                tp = round(price - tp_dist, 2)
                sl = round(sl_price, 2)

                return {
                    "pattern": "trend_hunter_sell",
                    "strategy": "TREND_HUNTER",
                    "direction": "SELL",
                    "entry": round(price, 2),
                    "sl": sl,
                    "tp": tp,
                    "sl_distance": round(sl_dist, 2),
                    "tp_distance": round(tp_dist, 2),
                    "rr": round(tp_dist / sl_dist, 2),
                    "grade": "A",
                }

    # شرط روند صعودی در M15
    if adx_ok and price_m15 > ema200_m15:
        distance_to_ema20 = abs(prev_close - float(prev_m5["ema_fast"]))

        is_bullish = price > open_price
        body_size = abs(price - open_price)
        # تأیید: Close در نیمه بالایی کندل (فشار خرید)
        close_in_upper_half = (high - price) < 0.5 * (high - low)

        pullback_ok = 0.3 * atr_ < distance_to_ema20 < 1.2 * atr_
        momentum_ok = body_size > 0.45 * atr_ and (body_size > prev_body or prev_bullish)
        m5_above_ema = price > ema20_m5

        if is_bullish and close_in_upper_half and pullback_ok and momentum_ok and m5_above_ema:
            sl_price = low - (0.7 * atr_)
            sl_dist = price - sl_price
            if 1.0 <= sl_dist <= 15.0:
                tp_dist = sl_dist * 2.2
                tp = round(price + tp_dist, 2)
                sl = round(sl_price, 2)

                return {
                    "pattern": "trend_hunter_buy",
                    "strategy": "TREND_HUNTER",
                    "direction": "BUY",
                    "entry": round(price, 2),
                    "sl": sl,
                    "tp": tp,
                    "sl_distance": round(sl_dist, 2),
                    "tp_distance": round(tp_dist, 2),
                    "rr": round(tp_dist / sl_dist, 2),
                    "grade": "A",
                }

    return None