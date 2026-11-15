#!/usr/bin/env python3
"""Bind Android shell regression to v1.9.1 APK; use the manual-ID field for IME coverage."""
from pathlib import Path
source=Path(__file__).with_name('v182_android_shell_ui.py')
code=source.read_text().replace('.release/v182-','.release/v191-').replace('test/v182_android_shell_ui.html','test/v191_android_shell_ui.html')
exec(compile(code,str(source),'exec'),{'__name__':'__main__','__file__':str(source)})
