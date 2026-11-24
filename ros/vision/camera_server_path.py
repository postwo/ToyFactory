"""카메라 서버 패키지(glr_camera_server)를 설치 없이 소스에서 불러올 수 있게 경로를 보탠다.

검출 코어(color_detector, fruit_color …)는 카메라 서버 패키지에 한 벌만 있고, 이 폴더의 도구들이 가져다 쓴다.
각 스크립트가 같은 sys.path 꼼수를 되풀이하지 않도록 여기에 모았다.
"""
import sys
from pathlib import Path

CAMERA_SERVER_SRC = Path(__file__).resolve().parent.parent / "src" / "glr_camera_server"


def ensure_camera_server_on_path() -> None:
    try:
        import glr_camera_server  # noqa: F401  (설치돼 있으면 그대로 쓴다)
    except ImportError:
        if str(CAMERA_SERVER_SRC) not in sys.path:
            sys.path.insert(0, str(CAMERA_SERVER_SRC))
