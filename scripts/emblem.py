"""Build native multi-size icon resources directly from the monogram's design coordinates."""
from PIL import Image,ImageDraw
from pathlib import Path
root=Path(__file__).resolve().parents[1]
out=Image.new("RGBA",(1280,1280))
draw=ImageDraw.Draw(out)
draw.rounded_rectangle((0,0,1279,1279),radius=272,fill="#17191c",outline="#2e3237",width=16)
for path in [[(0,38),(14,2),(27,2),(22,15),(37,15),(42,2),(55,2),(41,38),(28,38),(33,25),(18,25),(13,38)],
             [(46,38),(53.5,19),(61,19),(53.5,38)]]:
    draw.polygon([(round(16*(9+x)),16*(20+y)) for x,y in path],fill="#ff9c45")
out.save(root/"branding/HprStudio.ico",sizes=[(i,i) for i in (16,20,24,32,40,48,64,128,256)])
