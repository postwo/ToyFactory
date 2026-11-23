# 분석 예시

실제 실행 폴더는 저장소 루트의 `runs/<실행 이름>/` 에 있고 git 에서 제외된다 (`CONVENTIONS.md` 5.1).
여기에는 실행 폴더가 어떤 모양인지 보여 주는 예시 파일만 둔다.

| 예시 | 내용 |
|---|---|
| `test_run_01/` | LIMO 주행 rosbag(12 MB, 2026-10-28) 의 `metadata.yaml` 과 그 요약으로 만든 프롬프트 |
| `test_run_02/` | LIMO 주행 rosbag(83 MB, 2026-11-09, 약 11분) 의 `metadata.yaml` 과 프롬프트 |

rosbag 원본(`.db3`)은 용량 때문에 커밋하지 않는다. 원본은 LIMO 의 `~/wego_ws/bagfiles/<실행 이름>/` 에 있다.
다시 분석하려면 원본을 `runs/<실행 이름>/bagfiles/` 로 복사하고 실행한다.

```bash
python3 -m analysis.analyze runs/test_run_01
```
