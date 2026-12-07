"""system.yaml 환경 변수 덮어쓰기 시험 (ROS·FastAPI 없이)."""
import pytest

from glr_main_server.config import EnvOverrides, load_config


def _cfg():
    return {'network': {'pc1_ip': '192.168.0.10', 'ai_server_url': 'http://localhost:8001'},
            'main_server': {'host': '0.0.0.0', 'port': 8000}}


def test_no_env_keeps_values():
    assert EnvOverrides({}).apply(_cfg()) == _cfg()


def test_env_overrides_strings_and_port_as_int():
    cfg = EnvOverrides({'GLR_PC1_IP': '10.0.0.5', 'GLR_AI_SERVER_URL': 'http://10.0.0.6:8001',
                        'GLR_API_HOST': '127.0.0.1', 'GLR_API_PORT': '9000'}).apply(_cfg())
    assert cfg['network']['pc1_ip'] == '10.0.0.5'
    assert cfg['network']['ai_server_url'] == 'http://10.0.0.6:8001'
    assert cfg['main_server'] == {'host': '127.0.0.1', 'port': 9000}


def test_blank_value_is_ignored():
    assert EnvOverrides({'GLR_PC1_IP': '   ', 'GLR_API_PORT': ''}).apply(_cfg()) == _cfg()


def test_missing_section_is_created():
    cfg = EnvOverrides({'GLR_LIMO_IP': '10.0.0.7'}).apply({})
    assert cfg == {'network': {'limo_ip': '10.0.0.7'}}


def test_bad_port_names_the_variable():
    with pytest.raises(ValueError, match='GLR_API_PORT'):
        EnvOverrides({'GLR_API_PORT': 'abc'}).apply(_cfg())


def test_load_config_applies_overrides(tmp_path):
    f = tmp_path / 'system.yaml'
    f.write_text("network:\n  pc1_ip: '1.1.1.1'\nmain_server:\n  host: '0.0.0.0'\n  port: 8000\n", encoding='utf-8')
    cfg = load_config(f, EnvOverrides({'GLR_API_HOST': '127.0.0.1'}))
    assert cfg['main_server']['host'] == '127.0.0.1' and cfg['network']['pc1_ip'] == '1.1.1.1'


def test_main_server_url_override():
    cfg = EnvOverrides({'GLR_MAIN_SERVER_URL': 'http://10.0.0.8:8000'}).apply(_cfg())
    assert cfg['main_server']['url'] == 'http://10.0.0.8:8000'
