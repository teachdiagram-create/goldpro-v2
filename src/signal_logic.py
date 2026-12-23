from datetime import datetime, timezone, timedelta

from src.config import (
    compute_sl_tp,
    SL_CORR_MULT, TP_CORR_MULT, MAX_SL_USD,
    SL_ICHI_MULT, TP_ICHI_MULT, MIN_SL_USD, MIN_TP_USD,
    ALLOWED_GRADES, STRATEGY_PARAMS,
)
from src.strategy import (
    detect_double_top_sell,
    detect_double_bottom_buy,
    detect_trend_signal,
    check_divergence,
)
from src.strategy_ny_breakout import detect_ny_breakout_signal
from src.strategy_v6 import detect_v6_signal
from src.strategy_trend_hunter import detect_trend_hunter_signal
from src.strategy_liquidity_sweep import detect_liquidity_sweep_signal
from src.strategy_momentum import detect_momentum_signal

# اولویت استراتژی‌ها برای حل تعارض سیگنال‌های هم‌زمان
STRATEGY_PRIORITY = {
    "TREND": 1,
    "MOMENTUM": 2,
    "TREND_HUNTER": 3,
    "NY_BREAKOUT": 4,
    "V6_STRUCTURE": 5,
    "LIQ_SWEEP": 6,
    "RANGE": 7,
}


def _is_market_closed_or_opening(dt_str: str) -> bool:
    try:
        dt = datetime.fromisoformat(dt_str.replace(" ", "T"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        weekday = dt.weekday()
        hour = dt.hour
        if weekday == 5:
            return True
        if weekday == 6 and hour < 23:
            return True
        if weekday == 4 and hour >= 21:
            return True
        return False
    except Exception:
        return False


def _make_signal_id(prefix: str, timestamp_id: str, side: str) -> str:
    side_char = "B" if side == "BUY" else "S"
    return f"{prefix}-{side_char}-{timestamp_id}"


def _compute_quality(
    adx_val: float,
    atr_val: float,
    rsi_val: float,
    side: str,
    strategy: str,
    divergence: bool = False,
) -> dict:
    score = 50
    flags = []
    warnings = []

    adx_min_map = {
        "TREND": 22,
        "MOMENTUM": 20,
        "TREND_HUNTER": 25,
        "NY_BREAKOUT": 20,
        "V6_STRUCTURE": 20,
        "LIQ_SWEEP": 18,
        "RANGE": 15,
    }
    adx_min = adx_min_map.get(strategy, 20)

    if adx_val is None:
        warnings.append("ADX نامشخص")
    elif adx_val >= 50:
        score += 30
        flags.append("ADX قوی")
    elif adx_val >= 35:
        score += 20
        flags.append("ADX خوب")
    elif adx_val >= adx_min:
        score += 10
    elif adx_val >= adx_min - 5:
        score -= 5
        warnings.append("ADX ضعیف")
    else:
        score -= 20
        warnings.append("ADX خیلی ضعیف")

    if atr_val is None:
        warnings.append("ATR نامشخص")
    elif atr_val < 0.5:
        score -= 25
        warnings.append("ATR خیلی کم")
    elif atr_val < 1.0:
        score -= 10
        warnings.append("ATR کم")
    elif atr_val <= 4.0:
        score += 10
        flags.append("ATR مناسب")
    elif atr_val <= 6.0:
        score -= 5
        warnings.append("ATR بالا")
    else:
        score -= 15
        warnings.append("ATR خیلی بالا")

    if rsi_val is not None:
        if strategy == "RANGE":
            if side == "SELL" and rsi_val >= 70:
                score += 15
                flags.append("RSI اشباع خرید")
            elif side == "SELL" and rsi_val >= 60:
                score += 5
            elif side == "BUY" and rsi_val <= 30:
                score += 15
                flags.append("RSI اشباع فروش")
            elif side == "BUY" and rsi_val <= 40:
                score += 5
            else:
                score -= 10
                warnings.append("RSI نامناسب برای رنج")
        else:
            if side == "BUY" and 45 <= rsi_val <= 70:
                score += 10
                flags.append("RSI در محدوده")
            elif side == "SELL" and 30 <= rsi_val <= 55:
                score += 10
                flags.append("RSI در محدوده")

    if divergence:
        score += 15
        flags.append("واگرایی تایید شد")

    score = max(0, min(100, score))
    if score >= 80:
        grade = "A"
    elif score >= 65:
        grade = "B"
    elif score >= 50:
        grade = "C"
    else:
        grade = "D"
    return {"score": score, "grade": grade, "flags": flags, "warnings": warnings}


def _build_reason(setup: dict, side: str, strategy: str) -> str:
    if strategy == "RANGE":
        if side == "SELL":
            return f"RSI double top: {setup.get('peak1_value')} -> {setup.get('peak2_value')}"
        else:
            return f"RSI double bottom: {setup.get('trough1_value')} -> {setup.get('trough2_value')}"
    elif strategy == "TREND":
        return "EMA Cross + MACD"
    elif strategy == "NY_BREAKOUT":
        return f"NY ORB {side}: Range {setup.get('range_low')}-{setup.get('range_high')}"
    elif strategy == "V6_STRUCTURE":
        return f"V6 Structure {side}: Trend {setup.get('structure_trend')}"
    elif strategy == "TREND_HUNTER":
        return f"Trend Hunter {side}: Strong trend + Pullback"
    elif strategy == "LIQ_SWEEP":
        return f"Liquidity Sweep {side}: Session boundary + RSI divergence"
    elif strategy == "MOMENTUM":
        return f"Momentum {side}: EMA Cross + ATR filter"
    return f"{side} signal"


def evaluate_all_signals(df_m5, df_m15, df_dxy_m5=None, df_dxy_m15=None):
    closed_m5 = df_m5.iloc[:-1]
    current_m5 = closed_m5.iloc[-1]
    rsi_series_m5 = closed_m5["rsi"]

    price = float(current_m5["close"])
    atr_ = float(current_m5["atr"])
    adx_ = float(current_m5["adx"])
    rsi_ = float(current_m5["rsi"])

    dt_raw = current_m5["datetime"]
    if isinstance(dt_raw, str):
        dt_obj = datetime.fromisoformat(dt_raw.replace(" ", "T"))
    else:
        dt_obj = dt_raw
    if dt_obj.tzinfo is None:
        dt_obj = dt_obj.replace(tzinfo=timezone.utc)

    closed_time = dt_obj + timedelta(minutes=5)
    dt_str = closed_time.isoformat()

    if _is_market_closed_or_opening(dt_str):
        return []

    timestamp_id = closed_time.strftime("%Y%m%d-%H%M")

    base = {
        "timeframe": "5min",
        "rsi": round(rsi_, 1),
        "adx": round(adx_, 1),
        "atr": round(atr_, 2),
        "time": dt_str,
        "signal_time": dt_str,
    }

    all_signals = []

    # ─── NY ORB BREAKOUT ───
    ny_signal = detect_ny_breakout_signal(df_m5)
    if ny_signal:
        side = ny_signal["direction"]
        if side == "BUY":
            sl_price = ny_signal["sl_candle_low"]
            sl_dist = price - sl_price
            tp_dist = sl_dist * 2.5
            tp = round(price + tp_dist, 2)
            sl = round(sl_price, 2)
        else:
            sl_price = ny_signal["sl_candle_high"]
            sl_dist = sl_price - price
            tp_dist = sl_dist * 2.5
            tp = round(price - tp_dist, 2)
            sl = round(sl_price, 2)

        if 1.0 <= sl_dist <= 12.0:
            rr = round(tp_dist / sl_dist, 2) if sl_dist > 0 else 0
            q = _compute_quality(adx_, atr_, rsi_, side, "NY_BREAKOUT")
            all_signals.append({
                **base,
                "signal_id": _make_signal_id("N", timestamp_id, side),
                "side": side,
                "entry": round(price, 2),
                "sl": sl,
                "tp": tp,
                "sl_distance": round(sl_dist, 2),
                "tp_distance": round(tp_dist, 2),
                "rr": rr,
                "strategy": "NY_BREAKOUT",
                "quality": q,
                "grade": q["grade"],
                "reason": _build_reason(ny_signal, side, "NY_BREAKOUT"),
                "valid": True,
            })

    # ─── V6 STRUCTURE ───
    v6_signal = detect_v6_signal(df_m5, df_m15)
    if v6_signal:
        side = v6_signal["direction"]
        if side == "BUY":
            sl_price = v6_signal["local_low"] - (0.5 * atr_)
            sl_dist = price - sl_price
            if 1.0 <= sl_dist <= 15.0:
                tp_dist = sl_dist * 1.5
                tp = round(price + tp_dist, 2)
                sl = round(sl_price, 2)
                rr = round(tp_dist / sl_dist, 2)
                if rr >= 1.5:
                    q = _compute_quality(adx_, atr_, rsi_, side, "V6_STRUCTURE")
                    all_signals.append({
                        **base,
                        "signal_id": _make_signal_id("V6", timestamp_id, side),
                        "side": side,
                        "entry": round(price, 2),
                        "sl": sl,
                        "tp": tp,
                        "sl_distance": round(sl_dist, 2),
                        "tp_distance": round(tp_dist, 2),
                        "rr": rr,
                        "strategy": "V6_STRUCTURE",
                        "quality": q,
                        "grade": q["grade"],
                        "reason": _build_reason(v6_signal, side, "V6_STRUCTURE"),
                        "valid": True,
                    })
        else:
            sl_price = v6_signal["local_high"] + (0.5 * atr_)
            sl_dist = sl_price - price
            if 1.0 <= sl_dist <= 15.0:
                tp_dist = sl_dist * 1.5
                tp = round(price - tp_dist, 2)
                sl = round(sl_price, 2)
                rr = round(tp_dist / sl_dist, 2)
                if rr >= 1.5:
                    q = _compute_quality(adx_, atr_, rsi_, side, "V6_STRUCTURE")
                    all_signals.append({
                        **base,
                        "signal_id": _make_signal_id("V6", timestamp_id, side),
                        "side": side,
                        "entry": round(price, 2),
                        "sl": sl,
                        "tp": tp,
                        "sl_distance": round(sl_dist, 2),
                        "tp_distance": round(tp_dist, 2),
                        "rr": rr,
                        "strategy": "V6_STRUCTURE",
                        "quality": q,
                        "grade": q["grade"],
                        "reason": _build_reason(v6_signal, side, "V6_STRUCTURE"),
                        "valid": True,
                    })

    # ─── TREND HUNTER ───
    th_signal = detect_trend_hunter_signal(df_m5, df_m15)
    if th_signal:
        side = th_signal["direction"]
        q = _compute_quality(adx_, atr_, rsi_, side, "TREND_HUNTER")
        all_signals.append({
            **base,
            "signal_id": _make_signal_id("TH", timestamp_id, side),
            "side": side,
            "entry": round(price, 2),
            "sl": th_signal["sl"],
            "tp": th_signal["tp"],
            "sl_distance": th_signal["sl_distance"],
            "tp_distance": th_signal["tp_distance"],
            "rr": th_signal["rr"],
            "strategy": "TREND_HUNTER",
            "quality": q,
            "grade": q["grade"],
            "reason": _build_reason(th_signal, side, "TREND_HUNTER"),
            "valid": True,
        })

    # ─── LIQUIDITY SWEEP ───
    liq_signal = detect_liquidity_sweep_signal(df_m5, df_m15)
    if liq_signal:
        side = liq_signal["direction"]
        q = _compute_quality(adx_, atr_, rsi_, side, "LIQ_SWEEP")
        all_signals.append({
            **base,
            "signal_id": _make_signal_id("LIQ", timestamp_id, side),
            "side": side,
            "entry": round(price, 2),
            "sl": liq_signal["sl"],
            "tp": liq_signal["tp"],
            "sl_distance": liq_signal["sl_distance"],
            "tp_distance": liq_signal["tp_distance"],
            "rr": liq_signal["rr"],
            "strategy": "LIQ_SWEEP",
            "quality": q,
            "grade": q["grade"],
            "reason": _build_reason(liq_signal, side, "LIQ_SWEEP"),
            "valid": True,
        })

    # ─── MOMENTUM ───
    mom_signal = detect_momentum_signal(df_m5, df_m15)
    if mom_signal:
        side = mom_signal["direction"]
        q = _compute_quality(adx_, atr_, rsi_, side, "MOMENTUM")
        all_signals.append({
            **base,
            "signal_id": _make_signal_id("MOM", timestamp_id, side),
            "side": side,
            "entry": round(price, 2),
            "sl": mom_signal["sl"],
            "tp": mom_signal["tp"],
            "sl_distance": mom_signal["sl_distance"],
            "tp_distance": mom_signal["tp_distance"],
            "rr": mom_signal["rr"],
            "strategy": "MOMENTUM",
            "quality": q,
            "grade": q["grade"],
            "reason": _build_reason(mom_signal, side, "MOMENTUM"),
            "valid": True,
        })

    # ─── RANGE (فقط در رنج واقعی + تأیید قیمت) ───
    range_params = STRATEGY_PARAMS.get("RANGE", {})
    range_adx_max = range_params.get("adx_max", 22)
    if adx_ < range_adx_max:
        sell_setup = detect_double_top_sell(rsi_series_m5, df=closed_m5)
        if sell_setup:
            sl, tp, sd, td, rr = compute_sl_tp(
                "SELL",
                price,
                atr_,
                sl_mult_override=range_params.get("sl_atr_mult", 1.0),
                tp_mult_override=range_params.get("tp_atr_mult", 1.5),
            )
            if sl is not None:
                divergence = check_divergence(closed_m5, "SELL")
                q = _compute_quality(adx_, atr_, rsi_, "SELL", "RANGE", divergence)
                all_signals.append({
                    **base,
                    "signal_id": _make_signal_id("R", timestamp_id, "SELL"),
                    "side": "SELL",
                    "entry": round(price, 2),
                    "sl": sl,
                    "tp": tp,
                    "sl_distance": sd,
                    "tp_distance": td,
                    "rr": rr,
                    "strategy": "RANGE",
                    "quality": q,
                    "grade": q["grade"],
                    "reason": _build_reason(sell_setup, "SELL", "RANGE"),
                    "valid": True,
                })

        buy_setup = detect_double_bottom_buy(rsi_series_m5, df=closed_m5)
        if buy_setup:
            sl, tp, sd, td, rr = compute_sl_tp(
                "BUY",
                price,
                atr_,
                sl_mult_override=range_params.get("sl_atr_mult", 1.0),
                tp_mult_override=range_params.get("tp_atr_mult", 1.5),
            )
            if sl is not None:
                divergence = check_divergence(closed_m5, "BUY")
                q = _compute_quality(adx_, atr_, rsi_, "BUY", "RANGE", divergence)
                all_signals.append({
                    **base,
                    "signal_id": _make_signal_id("R", timestamp_id, "BUY"),
                    "side": "BUY",
                    "entry": round(price, 2),
                    "sl": sl,
                    "tp": tp,
                    "sl_distance": sd,
                    "tp_distance": td,
                    "rr": rr,
                    "strategy": "RANGE",
                    "quality": q,
                    "grade": q["grade"],
                    "reason": _build_reason(buy_setup, "BUY", "RANGE"),
                    "valid": True,
                })

    # ─── TREND (بهبود یافته + هم‌جهتی M15) ───
    trend_signal = detect_trend_signal(closed_m5, df_m15=df_m15)
    if trend_signal:
        side = trend_signal["direction"]
        sl, tp, sd, td, rr = compute_sl_tp(side, price, atr_, strategy="TREND")
        if sl is not None:
            q = _compute_quality(adx_, atr_, rsi_, side, "TREND")
            all_signals.append({
                **base,
                "signal_id": _make_signal_id("T", timestamp_id, side),
                "side": side,
                "entry": round(price, 2),
                "sl": sl,
                "tp": tp,
                "sl_distance": sd,
                "tp_distance": td,
                "rr": rr,
                "strategy": "TREND",
                "quality": q,
                "grade": q["grade"],
                "reason": _build_reason(trend_signal, side, "TREND"),
                "valid": True,
            })

    # فیلتر بر اساس ALLOWED_GRADES
    filtered_signals = [s for s in all_signals if s.get("grade") in ALLOWED_GRADES]

    # مرتب‌سازی بر اساس اولویت استراتژی و سپس گرید
    filtered_signals.sort(
        key=lambda s: (
            STRATEGY_PRIORITY.get(s["strategy"], 99),
            0 if s["grade"] == "A" else 1,
        )
    )

    for s in all_signals:
        if s.get("grade") not in ALLOWED_GRADES:
            print(f"🚫 سیگنال {s['strategy']} با گرید {s.get('grade')} فیلتر شد.")

    return filtered_signals