"""Make a local QA contact sheet of rendered PNGs; no external upload."""
import argparse
from pathlib import Path
from PIL import Image, ImageDraw

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('folder', type=Path)
parser.add_argument('pattern')
parser.add_argument('output', type=Path)
args = parser.parse_args()
files = sorted(args.folder.glob(args.pattern))
if not files:
    raise SystemExit('No images')
columns=3
tile_width,tile_height=600,465
sheet=Image.new('RGB',(columns*tile_width,((len(files)+columns-1)//columns)*tile_height),'#ffffff')
draw=ImageDraw.Draw(sheet)
for i,file in enumerate(files):
    img=Image.open(file).convert('RGB')
    img.thumbnail((tile_width-16,tile_height-30))
    x,y=(i%columns)*tile_width,(i//columns)*tile_height
    sheet.paste(img,(x+8,y+24))
    draw.text((x+8,y+5),file.name,fill='black')
sheet.save(args.output)
print(args.output)
