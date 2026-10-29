#!/usr/bin/env python3
"""Render the SVG master to a multi-resolution Windows ICO using local libraries.

Build-time only: Linux librsvg/Cairo plus Pillow. The generated ICO is committed;
Windows application/installer builds do not require these rendering libraries.
"""
import ctypes as C
from ctypes.util import find_library
from io import BytesIO
from pathlib import Path
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def function(library, name, result, *arguments):
    fn = getattr(library, name)
    fn.restype = result
    fn.argtypes = arguments
    return fn


def main():
    from PIL import Image
    names = [find_library(name) for name in ('rsvg-2', 'cairo', 'gobject-2.0')]
    if not all(names):
        raise SystemExit('Rendering requires local librsvg, Cairo and GObject libraries.')
    rsvg, cairo, gobject = [C.CDLL(name) for name in names]
    new = function(rsvg, 'rsvg_handle_new_from_data', C.c_void_p, C.c_char_p, C.c_size_t, C.c_void_p)
    render = function(rsvg, 'rsvg_handle_render_cairo', C.c_int, C.c_void_p, C.c_void_p)
    surface_new = function(cairo, 'cairo_image_surface_create', C.c_void_p, C.c_int, C.c_int, C.c_int)
    context_new = function(cairo, 'cairo_create', C.c_void_p, C.c_void_p)
    scale = function(cairo, 'cairo_scale', None, C.c_void_p, C.c_double, C.c_double)
    png = function(cairo, 'cairo_surface_write_to_png', C.c_int, C.c_void_p, C.c_char_p)
    context_free = function(cairo, 'cairo_destroy', None, C.c_void_p)
    surface_free = function(cairo, 'cairo_surface_destroy', None, C.c_void_p)
    unref = function(gobject, 'g_object_unref', None, C.c_void_p)
    source = (ROOT/'web/src/assets/home-inventory.svg').read_bytes()
    handle = new(source, len(source), None)
    if not handle:
        raise RuntimeError('Cannot read the SVG master.')
    frames = []
    try:
        with tempfile.TemporaryDirectory(prefix='household-icon-') as directory:
            for size in SIZES:
                surface = surface_new(0, size, size)  # CAIRO_FORMAT_ARGB32
                context = context_new(surface)
                try:
                    scale(context, size/64, size/64)
                    if not render(handle, context):
                        raise RuntimeError('SVG rendering failed.')
                    target = Path(directory)/f'{size}.png'
                    if png(surface, str(target).encode()) != 0:
                        raise RuntimeError('PNG encoding failed.')
                    with Image.open(BytesIO(target.read_bytes())) as image:
                        frames.append(image.convert('RGBA'))
                finally:
                    context_free(context)
                    surface_free(surface)
            target = ROOT/'desktop/windows/app.ico'
            frames[-1].save(target, format='ICO', sizes=[(n, n) for n in SIZES], append_images=frames[:-1])
            with Image.open(target) as result:
                if result.ico.sizes() != {(n, n) for n in SIZES}:
                    raise RuntimeError('ICO frame sizes do not match the requested sizes.')
            print('Generated '+str(target)+' ('+', '.join(map(str, SIZES))+' px).')
    finally:
        unref(handle)


if __name__ == '__main__':
    main()
