import hashlib
from pathlib import Path
import shutil
import urllib.request

ROOT = Path(__file__).resolve().parents[1]

MODEL = 'vosk-model-small-cn-0.22.zip'
MODEL_SHA256 = '3af8b0e7e0f835ae9d414ce5df580237a3cfb08d586c9fbbb0f7ff29ad5b14ba'

def prepare_speech_model():
    target = ROOT/'.release'/MODEL
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.is_file():
        download = target.with_suffix('.download')
        try:
            with urllib.request.urlopen('https://alphacephei.com/vosk/models/'+MODEL, timeout=90) as source, download.open('wb') as output:
                shutil.copyfileobj(source, output)
            with download.open('rb') as source:
                if hashlib.file_digest(source, 'sha256').hexdigest() != MODEL_SHA256:
                    raise RuntimeError('离线中文模型 SHA-256 校验失败')
            download.replace(target)
        finally:
            download.unlink(missing_ok=True)
    with target.open('rb') as source:
        if hashlib.file_digest(source, 'sha256').hexdigest() != MODEL_SHA256:
            raise RuntimeError('本机离线中文模型 SHA-256 校验失败')
    return target
