# -*- coding: utf-8 -*-
"""从素材（立绘 + 三视图）中程序化提取的配色。

采样方式：对三视图做“色相 + 明度”掩膜后取中位色，比按坐标猜更可靠；
早期整图 k-means 会把蓝发与靛蓝外袍混成一个紫色，已弃用。

    hair         #796FC9   p10 #4F459A  p90 #9A94E3   蓝紫长发（亮部）
    hair_shadow  #433B7B   p10 #312B64               发暗部
    iris         #5F55B6   p90 #7F70D7               眼瞳 / 宝石
    skin         #DAB6A1   p90 #F4D0BD               皮肤
    ivory        #EEE5ED                             立领白裙
    cloak        #332D64   p10 #252051               深靛外袍（中间调）
    cloak_dark   #19143A                             外袍最暗
    gold         #F2D5A2   p10 #C1A775               金边 / 刺绣
"""

# --- 素材原始采样值（供参考 / 二次创作） -------------------------------------
SOURCE = {
    "hair":         "#796FC9",
    "hair_shadow":  "#433B7B",
    "iris":         "#5F55B6",
    "skin":         "#DAB6A1",
    "ivory":        "#EEE5ED",
    "cloak":        "#332D64",
    "cloak_dark":   "#19143A",
    "gold":         "#F2D5A2",
    "gold_deep":    "#C1A775",
    "mauve":        "#AA8D8D",
}

# --- Q 版实际使用调色（小尺寸下提亮、提高对比，保持素材气质） ----------------
PAL = {
    # 头发
    "hair":        "#8B82D6",
    "hair_shadow": "#5B52A6",
    "hair_dark":   "#433B7B",
    "hair_light":  "#B3ACEC",
    "hair_shine":  "#DCD8FA",
    # 皮肤
    "skin":        "#FBDFCD",
    "skin_shadow": "#EFC0AC",
    "skin_line":   "#D1977F",
    "blush":       "#F4A0AE",
    # 眼睛
    "eye_white":   "#FFFBFE",
    "iris":        "#6E63C8",
    "iris_dark":   "#453C9C",
    "iris_light":  "#9A92E8",
    # 服装
    "ivory":       "#F4ECF4",
    "ivory_shade": "#DCD0DE",
    "cloak":       "#332D64",
    "cloak_dark":  "#211C46",
    "cloak_mid":   "#443D7E",
    "gold":        "#F2D5A2",
    "gold_mid":    "#D8B77E",
    "gold_deep":   "#B08F5E",
    "ribbon":      "#7A6FDC",
    "ribbon_dark": "#544BAE",
    # 线稿 / 描边
    "line":        "#2A2350",
    # 透明色键（tkinter -transparentcolor）；刻意与 line 不同，避免描边被抠掉
    "key":         "#2E2140",
}

KEY_HEX = PAL["key"]
