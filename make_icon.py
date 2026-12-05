"""Делает cliptool.ico для сборки exe (запускается из build.bat)."""
from PIL import Image, ImageDraw

image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
draw = ImageDraw.Draw(image)
draw.ellipse((2, 2, 62, 62), fill=(30, 26, 43, 255))
draw.ellipse((16, 16, 48, 48), fill=(139, 92, 246, 255))
image.save("cliptool.ico", format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64)])
