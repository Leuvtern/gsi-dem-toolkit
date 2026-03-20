"""
Prefecture bounding boxes and JIS X 0401 code mappings for all 47 Japanese prefectures.

Provides WGS84 bounding boxes focused on main landmass / urban areas (excludes
remote islands for most prefectures).
"""
from __future__ import annotations

# All 47 prefecture bounding boxes (WGS84: west, south, east, north)
# Main landmass / urban area focus — excludes remote islands for most prefectures.
PREFECTURE_BBOX: dict[str, tuple[float, float, float, float]] = {
    # Hokkaido
    "hokkaido": (139.33, 41.34, 145.82, 45.52),
    # Tohoku
    "aomori": (139.49, 40.22, 141.68, 41.55),
    "iwate": (139.64, 38.75, 141.98, 40.43),
    "miyagi": (140.27, 37.77, 141.67, 39.00),
    "akita": (139.69, 39.18, 140.98, 40.52),
    "yamagata": (139.52, 37.73, 140.64, 39.20),
    "fukushima": (139.17, 36.79, 141.04, 37.97),
    # Kanto
    "ibaraki": (139.69, 35.74, 140.85, 36.96),
    "tochigi": (139.33, 36.20, 140.29, 37.15),
    "gunma": (138.64, 36.00, 139.68, 37.06),
    "saitama": (138.71, 35.76, 139.91, 36.29),
    "chiba": (139.75, 34.90, 140.87, 35.99),
    "tokyo": (138.94, 35.50, 139.92, 35.90),
    "kanagawa": (139.02, 35.12, 139.75, 35.67),
    # Chubu
    "niigata": (137.84, 36.73, 140.03, 38.55),
    "toyama": (136.77, 36.27, 137.76, 36.99),
    "ishikawa": (136.23, 36.07, 137.33, 37.85),
    "fukui": (135.54, 35.32, 136.87, 36.29),
    "yamanashi": (138.18, 35.19, 139.17, 35.95),
    "nagano": (137.32, 35.21, 138.73, 37.03),
    "gifu": (136.26, 35.14, 137.65, 36.47),
    "shizuoka": (137.47, 34.56, 139.17, 35.64),
    "aichi": (136.67, 34.57, 137.60, 35.43),
    # Kinki
    "mie": (135.85, 33.73, 136.99, 35.18),
    "shiga": (135.78, 34.77, 136.45, 35.65),
    "kyoto": (134.85, 34.70, 136.06, 35.78),
    "osaka": (135.10, 34.27, 135.77, 34.83),
    "hyogo": (134.25, 34.30, 135.47, 35.68),
    "nara": (135.61, 33.85, 136.22, 34.72),
    "wakayama": (135.07, 33.43, 136.07, 34.38),
    # Chugoku
    "tottori": (133.17, 35.08, 134.53, 35.62),
    "shimane": (131.67, 34.32, 133.38, 36.35),
    "okayama": (133.25, 34.37, 134.42, 35.35),
    "hiroshima": (132.06, 34.05, 133.42, 35.11),
    "yamaguchi": (130.90, 33.70, 132.25, 34.77),
    # Shikoku
    "tokushima": (133.55, 33.54, 134.81, 34.27),
    "kagawa": (133.56, 34.06, 134.45, 34.51),
    "ehime": (132.01, 32.89, 133.69, 34.15),
    "kochi": (132.47, 32.70, 134.31, 33.88),
    # Kyushu
    "fukuoka": (130.02, 33.15, 130.93, 33.90),
    "saga": (129.74, 33.00, 130.54, 33.62),
    "nagasaki": (128.60, 32.57, 130.41, 34.71),
    "kumamoto": (130.00, 32.08, 131.24, 33.40),
    "oita": (130.82, 32.71, 131.96, 33.75),
    "miyazaki": (130.69, 31.37, 131.88, 32.83),
    "kagoshima": (129.99, 30.22, 131.33, 32.22),
    # Okinawa
    "okinawa": (127.30, 26.07, 128.28, 26.88),
}

# Prefecture code (JIS X 0401) -> name mapping
PREFECTURE_CODE: dict[str, str] = {
    "01": "hokkaido", "02": "aomori", "03": "iwate", "04": "miyagi",
    "05": "akita", "06": "yamagata", "07": "fukushima",
    "08": "ibaraki", "09": "tochigi", "10": "gunma", "11": "saitama",
    "12": "chiba", "13": "tokyo", "14": "kanagawa",
    "15": "niigata", "16": "toyama", "17": "ishikawa", "18": "fukui",
    "19": "yamanashi", "20": "nagano", "21": "gifu", "22": "shizuoka",
    "23": "aichi",
    "24": "mie", "25": "shiga", "26": "kyoto", "27": "osaka",
    "28": "hyogo", "29": "nara", "30": "wakayama",
    "31": "tottori", "32": "shimane", "33": "okayama", "34": "hiroshima",
    "35": "yamaguchi",
    "36": "tokushima", "37": "kagawa", "38": "ehime", "39": "kochi",
    "40": "fukuoka", "41": "saga", "42": "nagasaki", "43": "kumamoto",
    "44": "oita", "45": "miyazaki", "46": "kagoshima", "47": "okinawa",
}

# Reverse: name -> code
PREFECTURE_NAME_TO_CODE: dict[str, str] = {v: k for k, v in PREFECTURE_CODE.items()}
