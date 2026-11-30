"""FR5 매니퓰레이터 실행: 제어 노드 + (선택) FR5 상주 서버 fr5_server.

사용:
  ros2 launch glr_bringup manipulator.launch.py mock:=true       # 제어 노드만, 로봇에 접속하지 않음
  ros2 launch glr_bringup manipulator.launch.py                  # 제어 노드(실제 도메인)
  ros2 launch glr_bringup manipulator.launch.py fr5_server:=true # 위 + fr5_server 가 FR5 에 접속

fr5_server 는 접속만 맺고 로봇을 움직이지 않는다. 로봇은 한 곳에서만 접속할 수 있다.
설정은 config/manipulator.yaml.
"""
import importlib.util
import os

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, ExecuteProcess, IncludeLaunchDescription, OpaqueFunction
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration

HERE = os.path.dirname(__file__)


def _load_common():
    """설정 읽기와 mock 판단은 all.launch.py 의 것을 그대로 쓴다."""
    spec = importlib.util.spec_from_file_location('all_launch', os.path.join(HERE, 'all.launch.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _read_env_file(path):
    """KEY=VALUE 줄만 읽는다. 파일이 없으면 빈 값."""
    if not os.path.isfile(path):
        return {}
    values = {}
    with open(path, encoding='utf-8') as f:
        for line in f:
            key, sep, value = line.strip().partition('=')
            if sep and not key.startswith('#'):
                values[key.strip()] = value.split(' #')[0].strip().strip('"\'')
    return values


def _fr5_server(context, *_):
    if LaunchConfiguration('fr5_server').perform(context) != 'true':
        return []
    common = _load_common()
    if common.is_mock(context, common.load_config('system.yaml')):
        raise RuntimeError('mock 에서는 fr5_server 를 켜지 않는다 (실물 FR5 에 접속한다)')

    cfg = common.load_config('manipulator.yaml')
    server = cfg['fr5_server']
    root = os.path.expanduser(os.environ.get('GLR_MANIPULATOR_DIR') or cfg['manipulator_dir'])
    binary = os.path.join(root, server['binary'])
    if not os.access(binary, os.X_OK):
        raise RuntimeError(f'fr5_server 실행 파일이 없다: {binary} (빌드: ros/manipulator/README.md)')

    env = {**server.get('env', {}), **_read_env_file(os.path.join(root, server['env_file'])), **os.environ}
    missing = [name for name in server.get('required', []) if not env.get(name)]
    if missing:
        raise RuntimeError(f"환경 값이 없다: {', '.join(missing)} (export 하거나 {root}/{server['env_file']} 에 적는다)")

    cmd = [binary] + (['--socket', server['socket']] if server.get('socket') else [])
    # 도구들이 상대 경로(자세 파일, config/)를 쓰므로 manipulator 폴더에서 실행한다.
    return [ExecuteProcess(cmd=cmd, cwd=root, env={k: str(v) for k, v in env.items()},
                           name='fr5_server', output='screen', emulate_tty=True)]


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('mock', default_value='false'),
        DeclareLaunchArgument('fr5_server', default_value='false', description='true 면 FR5 에 접속하는 상주 서버를 켠다'),
        IncludeLaunchDescription(
            PythonLaunchDescriptionSource(os.path.join(HERE, 'control.launch.py')),
            launch_arguments={'mock': LaunchConfiguration('mock')}.items()),
        OpaqueFunction(function=_fr5_server),
    ])
