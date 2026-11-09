"""실행 스크립트 공통: 로그 설정, 카메라 인자, 오류 처리."""
import logging
import sys
from dataclasses import replace

from .errors import ConfigError, GestureError

log = logging.getLogger("hand_gesture")


def setup_logging(verbose=False):
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO,
                        format="%(asctime)s [%(levelname)s] %(message)s", datefmt="%H:%M:%S")


def parse_device(value):
    """'0' → 0, '/dev/v4l/by-id/...' → 그대로."""
    return int(value) if str(value).isdigit() else value


def override(section, **given):
    """실행 옵션 중 값이 주어진(None이 아닌) 것만 설정에 덮어쓴 새 설정."""
    return replace(section, **{k: v for k, v in given.items() if v is not None})


def run(main):
    """main()을 실행하고, 예상한 오류는 traceback 없이 한 줄로 알려 줌.

    종료 코드: 0 정상, 1 파일·카메라·데이터 문제, 2 잘못된 설정·인자, 130 Ctrl+C
    """
    try:
        main()
    except KeyboardInterrupt:
        print("\n중단했습니다.")
        sys.exit(130)
    except ConfigError as e:
        log.error("잘못된 설정: %s", e)
        sys.exit(2)
    except GestureError as e:
        log.error("%s", e)
        sys.exit(1)
