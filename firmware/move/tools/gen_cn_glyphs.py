"""生成 OLED 用的中文字模 glyphs_cn.h（24x24 单色）。
字体必须是开源授权（例如 SIL OFL 的 Noto Sans SC / Source Han Sans），字模会进固件，所以不要用系统自带的商业字体。
用法: python tools/gen_cn_glyphs.py <字体文件.otf/.ttf/.ttc>   （或设环境变量 GLYPH_FONT）
要加字就在 CHARS 里加，重新生成，再在固件里用对应的 CN_xxx 编号。"""
from PIL import Image, ImageDraw, ImageFont
import os
CHARS = [("NI", "你"), ("HAO", "好"), ("ZAO", "早"), ("AN", "安"), ("WAN", "晚"), ("SHANG", "上"), ("EXCL", "！")]
SZ = 24
import sys
FONT = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("GLYPH_FONT", "")
if not FONT: sys.exit("需要开源字体文件路径：python tools/gen_cn_glyphs.py <font>")
font = ImageFont.truetype(FONT, 22)
out = ["// glyphs_cn.h — 由 tools/gen_cn_glyphs.py 生成，别手改。24x24 单色字模（行优先，每行 3 字节，高位在左）", f"// 字体：{os.path.basename(FONT)}（SIL Open Font License 1.1）", "#pragma once", "#include <Arduino.h>", ""]
out.append("enum { " + ", ".join(f"CN_{n}" for n, _ in CHARS) + ", CN_COUNT };")
out.append(f"static const uint8_t CN_BITS[CN_COUNT][{SZ*SZ//8}] PROGMEM = {{")
for n, ch in CHARS:
    im = Image.new("L", (SZ, SZ), 0); d = ImageDraw.Draw(im)
    bb = d.textbbox((0, 0), ch, font=font); w, h = bb[2] - bb[0], bb[3] - bb[1]
    d.text(((SZ - w) // 2 - bb[0], (SZ - h) // 2 - bb[1]), ch, font=font, fill=255)
    px = [[1 if im.getpixel((x, y)) > 110 else 0 for x in range(SZ)] for y in range(SZ)]
    data = []
    for row in px:
        for b in range(0, SZ, 8): data.append(sum(bit << (7 - i) for i, bit in enumerate(row[b:b + 8])))
    out.append("  { " + ",".join(f"0x{v:02X}" for v in data) + f" }},  // {ch}")
    if n == "NI": print("预览（你）:\n" + "\n".join("".join("#" if v else "." for v in row) for row in px))
out.append("};")
open(os.path.join(os.path.dirname(__file__), "..", "quad_n8r8", "glyphs_cn.h"), "w").write("\n".join(out) + "\n")
print("已生成 glyphs_cn.h")
