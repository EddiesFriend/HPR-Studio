"""Readable Chinese/English labels from the local HPR RwRaster names.

CAT numbers refer to filenames, not keyboard positions or official translations.
The runtime index lets users override the display names independently.
"""
import re

CATEGORIES = {
    "Primitives": (0, "基础图形", "Primitives"),
    "Shapes": (1, "装饰图形", "Shapes"),
    "Colourable_Logos": (2, "可调色徽标", "Colourable logos"),
    "Coloured_Logos": (3, "彩色徽标", "Coloured logos"),
    "Logotype_Colourable": (4, "可调色字标", "Colourable logotypes"),
    "Logotype_Coloured": (5, "彩色字标", "Coloured logotypes"),
    "Stickers_Colourable": (6, "可调色贴纸", "Colourable stickers"),
    "Stickers_Coloured": (7, "彩色贴纸", "Coloured stickers"),
    "Patterns_Colourable": (8, "可调色纹样", "Colourable patterns"),
    "Patterns_Coloured": (9, "彩色纹样", "Coloured patterns"),
    "Premade_Wraps": (10, "预设涂装", "Premade wraps"),
    "Flags": (11, "国旗", "Flags"),
}

_FLAGS = {
    "ukraine": "乌克兰", "romania": "罗马尼亚", "uk": "英国", "brazil": "巴西",
    "sweden": "瑞典", "france": "法国", "canada": "加拿大", "netherlands": "荷兰",
    "germany": "德国", "norway": "挪威", "usa": "美国", "finland": "芬兰",
    "spain": "西班牙", "mexico": "墨西哥", "denmark": "丹麦", "southkorea": "韩国",
    "russia": "俄罗斯", "china": "中国", "italy": "意大利", "thailand": "泰国",
    "australia": "澳大利亚", "greece": "希腊", "portugal": "葡萄牙", "hungary": "匈牙利",
    "argentina": "阿根廷", "poland": "波兰", "japan": "日本",
}

# Semantic families where a clean label is more useful than the asset filename.
_FAMILIES = {
    "basicshapes": ("基础形状", "Basic shape"),
    "curvingshapes": ("曲线", "Curved shape"),
    "primitive": ("几何形", "Primitive"),
    "paintspats": ("喷漆", "Paint splatter"),
    "paintshpats": ("喷漆", "Paint splatter"),
    "radialgradient": ("径向渐变", "Radial gradient"),
    "lineargradient": ("线性渐变", "Linear gradient"),
    "gradient": ("渐变", "Gradient"),
    "line": ("线条", "Line"),
    "shape": ("形状", "Shape"),
    "number": ("数字", "Number"),
    "numbers": ("号码组", "Numbers"),
    "nfslogo": ("NFS 标志", "NFS logo"),
    "ealogo": ("EA 标志", "EA logo"),
    "stripes": ("条纹组", "Stripes"),
    "stripe": ("条纹", "Stripe"),
    "tribal": ("部落纹", "Tribal"),
    "arrow": ("箭头", "Arrow"),
    "brushstroke": ("笔触", "Brush stroke"),
    "burshstroke": ("笔触", "Brush stroke"),
    "combinationshapes": ("组合图形", "Combined shape"),
    "raceflag": ("方格旗", "Chequered flag"),
    "arabesque": ("蔓藤花纹", "Arabesque"),
    "tearsandrips": ("撕裂", "Torn edge"),
    "brokenglass": ("碎玻璃", "Broken glass"),
    "flames": ("火焰", "Flames"),
    "polygon": ("多边形", "Polygon"),
    "polygons": ("多边形", "Polygon"),
    "splat": ("喷溅", "Splat"),
    "ruststreaks": ("锈痕", "Rust streaks"),
    "rustflake": ("剥落锈迹", "Rust flakes"),
    "rustsolid": ("锈斑", "Rust patch"),
    "rustpart": ("局部锈迹", "Rust detail"),
    "roundshape": ("圆形", "Round shape"),
    "lightning": ("闪电", "Lightning"),
    "abstractpatterns": ("抽象纹样", "Abstract pattern"),
    "existingpatterns": ("经典纹样", "Classic pattern"),
    "halftonedecals": ("半色调", "Halftone"),
    "shardspatterns": ("碎片纹样", "Shard pattern"),
    "polygonpatterns": ("几何纹样", "Polygon pattern"),
    "computerpatterns": ("数码纹样", "Digital pattern"),
    "sharpiepatterns": ("手绘纹样", "Marker pattern"),
    "camouflage": ("迷彩", "Camouflage"),
    "tread": ("轮胎纹", "Tyre tread"),
    "graffiti": ("涂鸦", "Graffiti"),
    "circle": ("圆形", "Circle"),
    "square": ("方形", "Square"),
    "triangle": ("三角形", "Triangle"),
}
_PREFIXES = re.compile(
    r"^(?:basic_shapes_|curving_shapes_|combination_shapes_|brush_strokes_|"
    r"tears_and_rips_|broken_glass_|paint_spats_|halftone_decals_|"
    r"visceraladditions_\d+x\d+_primitive_|undercover_wraps_(?:part2_)?|"
    r"underground_wraps_|vector_shapes_|gradients_|patterns_|shapes_|"
    r"arrows_|rust_|ht_logo_|ht_wrap_|pkt5_|cy_stickers_|stickers_|slw_|pbw_)",
    re.I,
)
_SIZE = re.compile(r"(?:^|_)(?:\d{3,4}[x-]\d{3,4}(?:\(task2\))?|2048|TINT|checked|fixed)(?=_|$)", re.I)
_VISUAL = {
    # Confirmed against both the 128x128 icon and the D/M pair. File suffixes
    # are not reliable numbers for the several race-number font variants.
    "cy_stickers_4096x1024_number21": ("短横线", "Dash"),
    "Numbers_1024x1024_01": ("号码 95 · 右斜", "95 · right slant"),
    "Numbers_1024x1024_02": ("号码 95 · 直体", "95 · upright"),
    "Numbers_1024x1024_03": ("号码 87 · 粗体", "87 · bold"),
    "Numbers_1024x1024_04": ("号码 95 · 左斜", "95 · left slant"),
    "Stripes_2048x512_01": ("双线横条", "Double stripe"),
    "Stripes_2048x2048_01": ("三线横条", "Triple stripe"),
    "Shapes_4096x4096_radialsun": ("放射光纹 1", "Sunburst 1"),
    "Shapes_4096x4096_2_radialsun": ("放射光纹 2", "Sunburst 2"),
}


def label(folder: str, stem: str) -> tuple[str, str]:
    """Keep unknown proper names intact; never infer a logo solely from its ID."""
    if stem in _VISUAL:
        return _VISUAL[stem]
    if folder == "Flags":
        token = stem.rsplit("_", 1)[-1]
        if token.lower() in _FLAGS:
            en = "South Korea" if token.lower() == "southkorea" else token.title()
            return f"{_FLAGS[token.lower()]}国旗", f"{token if token.isupper() else en} flag"
    clean = _SIZE.sub("", _PREFIXES.sub("", stem)).strip("_")
    clean = re.sub(r"^(?:black_icon_|color_|[23]_)", "", clean, flags=re.I).strip("_") or stem
    base, _, number = re.fullmatch(r"(.*?)(_?)(\d*)", clean).groups()
    key = base.replace("_", "").lower()
    if key in _FAMILIES:
        zh, en = _FAMILIES[key]
        suffix = f" {int(number)}" if number else ""
        return zh + suffix, en + suffix
    readable = " ".join(t if not t.islower() else t.capitalize() for t in clean.split("_") if t)
    return readable, readable
