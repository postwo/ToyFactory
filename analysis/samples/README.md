# 분석 예시

실제 실행 폴더는 저장소 루트의 `runs/<실행 이름>/` 에 있고 git 에서 제외된다 (`CONVENTIONS.md` 5.1).
여기에는 실행 폴더가 어떤 모양인지 보여 주는 예시 파일만 둔다.

| 예시 | 내용 |
|---|---|
| `test_run_01/` | LIMO 주행 rosbag(12 MB, 2026-10-28) 의 `metadata.yaml` 과 그 요약으로 만든 프롬프트 |
| `test_run_02/` | LIMO 주행 rosbag(83 MB, 2026-11-09, 약 11분) 의 `metadata.yaml` 과 프롬프트 |
| `fr5_sample_01~04/` | FR5 키팅 **가짜** 실행 로그 (`python3 -m analysis.fake_fr5_log` 로 다시 만든다) |
| `fr5_expected.json` | 가짜 실행마다 정답 원인. 분석 흐름에는 쓰지 않는다 (폴더 이름에도 원인을 넣지 않았다) |

FR5 가짜 실행 4개: 01 정상, 02 트레이 인식 위치 오차로 빈손 잡기 → 재시도 성공,
03 카메라가 멀어 카드 인식 실패 → 중단, 04 파인애플을 얕게 잡고 빠르게 옮기다 놓침 → 중단.
2026-11-24 Ollama(qwen3.5:9b) 결과: 4개 모두 1순위 원인이 정답과 같았고 Claude Code 로 넘기지 않았다.

rosbag 원본(`.db3`)은 용량 때문에 커밋하지 않는다. 원본은 LIMO 의 `~/wego_ws/bagfiles/<실행 이름>/` 에 있다.
다시 분석하려면 원본을 `runs/<실행 이름>/bagfiles/` 로 복사하고 실행한다.

```bash
python3 -m analysis.analyze runs/test_run_01
cp -r analysis/samples/fr5_sample_02 runs/ && python3 -m analysis.analyze runs/fr5_sample_02   # FR5 (ROS 불필요)
```
