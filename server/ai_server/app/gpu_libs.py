"""pip 로 설치한 CUDA 라이브러리(nvidia-cublas-cu12, nvidia-cudnn-cu12)를 미리 불러온다.

ctranslate2 는 시스템 경로에서만 찾아서, LD_LIBRARY_PATH 를 따로 주지 않아도 되게 여기서 올린다.
"""
from __future__ import annotations

import ctypes
import site
from pathlib import Path

# 뒤의 것이 앞의 것에 의존한다
LIBRARIES = ("cublas/lib/libcublas.so.12", "cudnn/lib/libcudnn.so.9")


def preload_cuda_libraries(roots: list[str] | None = None, load=ctypes.CDLL) -> list[str]:
    """불러온 파일 경로를 돌려준다. 설치돼 있지 않으면 건너뛴다 (시스템에 있으면 그것을 쓴다)."""
    loaded = []
    for relative in LIBRARIES:
        for root in roots if roots is not None else site.getsitepackages():
            path = Path(root) / "nvidia" / relative
            if path.exists():
                load(str(path), mode=ctypes.RTLD_GLOBAL)
                loaded.append(str(path))
                break
    return loaded
