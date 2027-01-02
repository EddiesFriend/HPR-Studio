"""Original HPR Studio pictograms, drawn locally. Slot order is up, left, down, right."""
from functools import lru_cache
import re

from PIL import Image, ImageDraw, ImageFilter


@lru_cache(maxsize=2)
def _masks(cop):
    scale = 4
    ink = Image.new("L", (360 * scale, 60 * scale))
    g = ImageDraw.Draw(ink)

    def xy(points):
        return [(scale * (offset + x), scale * y) for x, y in points]

    def fill(*points, cut=False):
        g.polygon(xy(points), fill=0 if cut else 255)

    def bar(x, y, r, b, cut=False):
        g.rectangle(xy([(x,y),(r,b)]), fill=0 if cut else 255)

    def arc(x, y, r, a, b, w):
        g.arc(xy([(x-r,y-r),(x+r,y+r)]), a, b, fill=255, width=w*scale)

    offset = 0
    if cop:
        # Helicopter in profile with separate rotor and skids.
        bar(24, 9, 78, 13)
        bar(47, 13, 53, 21)
        fill((9,17),(15,17),(20,25),(37,27),(41,19),(62,19),(75,31),
             (75,37),(68,41),(43,41),(35,33),(12,31))
        fill((56,22),(61,22),(70,31),(56,31),cut=True)
        bar(44, 39, 49, 47)
        bar(61, 39, 66, 47)
        bar(37, 46, 72, 50)
    else:
        # Twin swept boost vanes.
        for x in [16, 42]:
            fill((x,10),(x+15,10),(x+33,30),(x+15,50),(x,50),(x+17,30))

    offset = 90
    # Pulse: lightning within paired wavefronts.
    fill((45,8),(61,8),(48,26),(59,26),(35,53),(41,34),(30,34))
    for a in [145, -35]:
        arc(45,30,32,a,a+70,5)
        arc(45,30,23,a,a+70,5)

    offset = 180
    # Portable strip with four raised teeth and a dotted roller.
    for x in (13, 29, 45, 61):
        fill((x,37),(x+10,12),(x+14,37))
    bar(10,37,79,46)
    for x in (18,34,50,66):
        bar(x,40,x+5,43,True)

    offset = 270
    if cop:
        # Striped roadblock on wide feet.
        bar(12,13,78,35)
        for x in [18,35,52]:
            fill((x,32),(x+9,16),(x+17,16),(x+8,32),cut=True)
        for x in [19,63]:
            bar(x,35,x+7,45)
            bar(x-5,45,x+12,49)
    else:
        # Antenna and severed carrier.
        for a in [207, 317]:
            arc(45,31,29,a,a+46,5)
            arc(45,31,20,a,a+46,5)
        fill((41,24),(49,24),(55,50),(35,50))
        fill((14,47),(69,8),(76,13),(20,53),cut=True)
        fill((20,50),(70,13),(75,17),(26,54))

    def shrink(im):
        return im.resize((360,60),Image.Resampling.BOX)

    return shrink(ink), shrink(ink.filter(ImageFilter.MaxFilter(17)))


def ribbon(cop: bool, color: str) -> Image.Image:
    """Return four original 90 x 60 RGBA cells with a contrasting keyline."""
    if type(cop) is not bool or not isinstance(color, str) or not re.fullmatch("#[0-9a-fA-F]{6}",color):
        raise ValueError("装备图标颜色无效")
    ink, edge = _masks(cop)
    rgb = tuple(bytes.fromhex(color[1:]))
    bright = sum(a*b for a,b in zip(rgb, (3,6,1))) > 880
    canvas = Image.new("RGBA", ink.size, (8,15,22) if bright else (245,250,255))
    canvas.putalpha(edge.point(lambda v: v*0.9))
    art = Image.new("RGBA", ink.size, rgb)
    art.putalpha(ink)
    result = Image.alpha_composite(canvas,art)
    result.paste((0,0,0,0),mask=result.getchannel("A").point(lambda v: 0 if v else 255))
    return result

def previews(png):
    """Lossless coverage maps used in both the design canvas and pack preview."""
    images = {}
    for name, cop in (("cop", True), ("racer", False)):
        for part, mask in zip(("Ink", "Edge"), _masks(cop)):
            result = Image.new("RGBA", mask.size, "white")
            result.putalpha(mask)
            images[name + part] = png(result)
    return images
