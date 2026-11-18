#!/usr/bin/env python3
"""Package the shared household mark for the web, Windows and Android."""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / 'web/src/assets'
ANDROID = ROOT / 'web/android/app/src/main/res/drawable-xxxhdpi'
WINDOWS_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
BACKGROUND = '#e8f1f9'


def centered_mark(mark, size, artwork_width):
    layer = Image.new('RGBA', (size, size))
    artwork = mark.copy()
    artwork.thumbnail((artwork_width, artwork_width), Image.Resampling.LANCZOS)
    layer.alpha_composite(artwork, ((size - artwork.width) // 2, (size - artwork.height) // 2))
    return layer


def main():
    with Image.open(ASSETS / 'home-inventory-mark.png') as source:
        mark = source.convert('RGBA')
    if mark.getchannel('A').getextrema()[0] != 0:
        raise RuntimeError('The shared mark needs a transparent background.')

    tile = Image.new('RGBA', (512, 512))
    ImageDraw.Draw(tile).rounded_rectangle((18, 18, 493, 493), radius=126,
                                           fill=BACKGROUND, outline='#cbdcec', width=6)
    tile.alpha_composite(centered_mark(mark, 512, 310))
    tile.resize((256, 256), Image.Resampling.LANCZOS).save(ASSETS / 'home-inventory-icon.png', optimize=True)

    ico = ROOT / 'desktop/windows/app.ico'
    frames = [tile.resize((size, size), Image.Resampling.LANCZOS) for size in WINDOWS_SIZES]
    sizes = [(size, size) for size in WINDOWS_SIZES]
    frames[-1].save(ico, format='ICO', sizes=sizes, append_images=frames[:-1])
    with Image.open(ico) as result:
        if result.ico.sizes() != set(sizes):
            raise RuntimeError('ICO frame sizes do not match the requested sizes.')

    ANDROID.mkdir(parents=True, exist_ok=True)
    # A 54dp mark inside the adaptive icon's 108dp artwork remains in its safe circle.
    foreground = centered_mark(mark, 432, 216)
    foreground.save(ANDROID / 'ic_household.png', optimize=True)
    monochrome = Image.new('RGBA', foreground.size, '#ffffff')
    monochrome.putalpha(foreground.getchannel('A'))
    monochrome.save(ANDROID / 'ic_household_monochrome.png', optimize=True)
    print('Generated the web icon, nine Windows ICO frames and Android launcher assets.')


if __name__ == '__main__':
    main()
