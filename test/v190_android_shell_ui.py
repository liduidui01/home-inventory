#!/usr/bin/env python3
"""Reuse the established Android shell cases, binding final v1.9.0 assets and separate evidence."""
from pathlib import Path

source=Path(__file__).with_name('v182_android_shell_ui.py')
code=source.read_text().replace('.release/v182-','.release/v190-')
exec(compile(code,str(source),'exec'),{'__name__':'__main__','__file__':str(source)})
