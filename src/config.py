import os
import sys


def _require(name: str) -> str:
    val = os.getenv(name, "").strip()
    if not val:
        print(f"Missing required secret: {name}")
        sys.exit(1)
    return val


# ==== Secrets ====
TELEGRAM_TOKEN = _require("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID = _require("TELEGRAM_CHAT_ID")
TWELVEDATA_KEY = _require("TWELVEDATA_KEY")

GH_GIST_ID = os.getenv("GH_GIST_ID", "").strip()
GH_PAT = os.getenv("GH_PAT", "").strip()
USE_GIST = bool(GH_GIST_ID and GH_PAT)

# ==== Market ====
SYMBOL = "XAU/USD"
DXY_SYMBOL = "DX-Y.NYB"
OUTPUT_SIZE = 300
TIMEFRAMES = ["5min", "15min"]

# ==== Indicators ====
EMA_FAST = 20
EMA_SLOW = 50
RSI_PERIOD = 14
ADX_PERIOD = 14
ATR_PERIOD = 14
MACD_FAST = 12
MACD_SLOW = 26
MACD_SIGNAL = 9

# ==== Signal filters (Global) ====
ADX_MIN = 15
RSI_BUY_MIN = 50
RSI_BUY_MAX = 70
RSI_SELL_MIN = 30
RSI_SELL_MAX = 50

# ==============================================================
#  SL/TP - تنظیمات اصلاح‌شده برای تایم‌فریم ۵ دقیقه (بهبود R/R)
# ==============================================================
SL_ATR_MULT = 2.0
TP_ATR_MULT = 3.0        # ← افزایش TP برای R/R بهتر (1.5)
MIN_SL_USD = 3.0
MIN_TP_USD = 5.0
MAX_SL_USD = 18.0        # ← افزایش سقف برای جلوگیری از استاپ‌اوت در نوسان بالا
MAX_TP_USD = 27.0

# استراتژی Correlation (همبستگی)
SL_CORR_MULT = 1.0
TP_CORR_MULT = 1.8

# ==============================================================
#  استراتژی ایچیموکو
# ==============================================================
SL_ICHI_MULT = 1.5
TP_ICHI_MULT = 2.8

# ==============================================================
#  تنظیمات اختصاصی هر استراتژی (پیشنهاد جدید)
# ==============================================================
STRATEGY_PARAMS = {
    "TREND_HUNTER": {
        "adx_min": 25,
        "adx_rising": True,
        "pullback_atr_min": 0.3,
        "pullback_atr_max": 1.2,
        "body_atr_min": 0.45,
        "sl_atr_mult": 0.7,       # SL بر اساس ATR کندل سیگنال + 0.7 ATR
        "rr_target": 2.2,
        "cooldown_min": 20,
        "use_dxy_filter": True,
    },
    "TREND": {
        "adx_min": 22,
        "sl_atr_mult": 2.0,
        "tp_atr_mult": 3.5,
        "cooldown_min": 15,
    },
    "MOMENTUM": {
        "adx_min": 20,
        "sl_atr_mult": 2.0,
        "tp_atr_mult": 3.5,
        "cooldown_min": 15,
    },
    "RANGE": {
        "adx_max": 20,            # فقط در بازار خنثی
        "rsi_buy_max": 35,        # خرید در اشباع فروش
        "rsi_sell_min": 65,       # فروش در اشباع خرید
        "sl_atr_mult": 1.0,       # SL تنگ در مرز رنج
        "tp_atr_mult": 1.5,       # TP نزدیک‌تر
        "cooldown_min": 25,
    },
}

# ==============================================================
#  Quality Filter
# ==============================================================
ALLOWED_GRADES = ["A", "B"]

# ==============================================================
#  Risk Management
# ==============================================================
MAX_OPEN_TRADES = 2          # ← افزایش برای بهره‌وری از چند استراتژی
SIGNAL_COOLDOWN_MIN = 15
TRADE_CHECK_MAX_BARS = 200

# ==== Ntfy ====
NTFY_TOPIC = "goldpro_roohollah_2026"
NTFY_ENABLED = True

# ==== SMS.ir ====
SMSIR_API_KEY = os.getenv("SMSIR_API_KEY", "").strip()
SMSIR_LINE_NUMBER = os.getenv("SMSIR_LINE_NUMBER", "").strip()
SMSIR_PHONE = os.getenv("SMSIR_PHONE", "").strip()
SMS_ENABLED = bool(SMSIR_API_KEY and SMSIR_LINE_NUMBER and SMSIR_PHONE)

# ==== State ====
STATE_FILE = "state.json"

# ==== Dashboard ====
DASHBOARD_URL = "https://teachdiagram-create.github.io/goldpro-v2/"


# ==============================================================
#  Helper: SL/TP Calculator (با سقف مطلق و پارامترهای استراتژی)
# ==============================================================
def compute_sl_tp(
    side: str,
    price: float,
    atr: float,
    strategy: str = None,
):
    if atr is None or atr <= 0 or price is None or price <= 0:
        return None, None, None, None, None

    # اگر پارامتر استراتژی موجود بود، از اون استفاده کن
    if strategy and strategy in STRATEGY_PARAMS:
        params = STRATEGY_PARAMS[strategy]
        sl_mult = params.get("sl_atr_mult", SL_ATR_MULT)
        tp_mult = params.get("tp_atr_mult", TP_ATR_MULT)
    else:
        sl_mult = SL_ATR_MULT
        tp_mult = TP_ATR_MULT

    sl_dist = max(sl_mult * atr, MIN_SL_USD)
    tp_dist = max(tp_mult * atr, MIN_TP_USD)

    sl_dist = min(sl_dist, MAX_SL_USD)
    tp_dist = min(tp_dist, MAX_TP_USD)

    if side == "SELL":
        sl = round(price + sl_dist, 2)
        tp = round(price - tp_dist, 2)
    elif side == "BUY":
        sl = round(price - sl_dist, 2)
        tp = round(price + tp_dist, 2)
    else:
        return None, None, None, None, None

    rr = tp_dist / sl_dist if sl_dist > 0 else 0
    return (sl, tp, round(sl_dist, 2), round(tp_dist, 2), round(rr, 2))