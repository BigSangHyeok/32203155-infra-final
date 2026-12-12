# 단국티켓 실험 증빙

[구축과 재생성 검증](build/reproduction.md) · [목표와 달성 여부](../docs/REPORT.md#sli와-slo-종합-판정) · [측정 방법](../docs/EXPERIMENTS.md) · [회차별 지표](sli.csv) · [AI 제안 검증](ai-verification.md)

## 결과를 확인하는 순서

2026년 12월 12일에 한국의 부하 PC에서 시드니로 요청을 보냈다. 아래 시간은 한국 시각이다. 원자료의 `+00:00` 시각에 9시간을 더하면 시나리오의 분 단위 기록과 대조할 수 있다.

| 시험 | 성공 / 발송 | 신규 확정 | 직접 확인할 자료 |
|---|---:|---:|---|
| [기준 7회](measurements/README.md) | 12,900 / 12,900 | 2,580 | [피크 표본](measurements/02-peak.csv) · [앱 처리 시간](measurements/server-times.json) · [자원 지표](measurements/cloudwatch.csv) · [예약 화면](measurements/aws-confirmed.png) |
| [S2 성장 10회](../scenarios/S2.md) | 27,300 / 27,300 | 5,460 | [조건별 결과](s2/comparison.csv) · [앱 로그 집계](s2/server.json) · [자원 지표](s2/cloudwatch.csv) · [검산 화면](s2/verification.png) |
| [S1 장애 4회](../scenarios/S1.md) | 3,599 / 3,600 | 720 | [대상 교체](s1/timeline.svg) · [마지막 회차 요청](s1/web3-2/samples.csv) · [경보](s1/alarm.json) · [검산 화면](s1/verification.png) |
| **시간을 정해 부하를 보낸 21회** | **43,799 / 43,800** | **8,760** | [원자료 경로와 회차별 판정](sli.csv) |

가입·예열·상태 확인·사후 조회와 마지막 한 자리 경합 시험은 집계에서 제외했다. [백업 복구](recovery/README.md)는 별도 원장 48건으로 검증했다. 합계는 표본 수를 대조할 때 사용하며, 달성 여부는 회차별로 평가한다.

## 시나리오별 근거

### S2 성장

- [상황과 목표](../scenarios/S2.md#1-상황과-목표) → [분 단위 타임라인](../scenarios/S2.md#3-분-단위-타임라인) → [포스트모템](../scenarios/S2.md#4-포스트모템)
- [실행 기록](s2/runs.json)에서 평시 N1에 이어 웹 2개로 [A1](s2/A1.csv)과 [C1](s2/C1.csv)부터 세 쌍을 번갈아 측정했다. C는 부하 PC에서만 HTTPS 연결 12개를 미리 열었다. 첫 1초 조회 p95 중앙값은 625.675ms에서 209.632ms로 줄었지만 준비에 622~644ms가 들었다.
- [증설 기록](s2/deployment.json)의 plan `596F8D89`로 [자동 확장 하한](../terraform/service.tf)을 2에서 3으로 올린 뒤 [B1](s2/B1.csv)부터 세 번 측정했다. [전후 비교](s2/comparison.svg)에서 예약 p95 중앙값은 218.871→217.574ms, 확정 1,000건당 추정 비용은 5.9% 증가했다. 기본값 2개를 유지했다.

### S1 장애

- [상황과 목표](../scenarios/S1.md#1-상황과-대응-목표) → [Terraform 변경](../scenarios/S1.md#3-대응과-terraform-변경) → [분 단위 타임라인](../scenarios/S1.md#4-분-단위-타임라인) → [포스트모템](../scenarios/S1.md#5-포스트모템)
- [배포 기록](s1/deployment.json)의 plan `4CCD1A37` 전후에 각각 2회 측정했다. [중단 요청](s1/web3-2/control.json)과 [대상 상태](s1/web3-2/targets.csv)를 요청별 시각에 맞추면 이탈과 교체를 구분할 수 있다. [네 회차 비교](../scenarios/S1.md#2-개선-전후-결과)에서 이탈 전 확정 359건을 모두 확인했다.
- 유일한 실패는 마지막 회차 시작 후 169.4초에 보낸 상세 조회였다. [ALB와 API의 같은 분 집계](s1/web3-2/gateway.json)와 [앱 기록](s1/web3-2/application.json)을 함께 봤다. 두 계층에서 관측한 502와 5xx를 중복 계산하지 않았다. 교체 완료 약 37초 뒤 발생했고 직접 원인은 확인되지 않았다.

### 별도 DB 복원

[사고 시각과 복원점](recovery/incident.json) → [원장](recovery/ledger.jsonl) → [48건 대조](recovery/reconciliation.csv) → [격리 앱의 검증 결과](recovery/probe.json) → [원본 재조회](recovery/after.json) · [검산 화면](recovery/verification.png)

사고 당시 고정한 복원 시점 19:18:30까지의 1~5번은 복원본에 연속으로 남았다. 이후 6~48번은 복원본에 없고 원본에는 모두 남았다. RPO는 사고 시각과 5번 확정 시각의 차이다. RTO에는 plan 승인 대기와 격리된 앱에서의 조회·신규 신청·재시도 검증을 포함했다. 공개 서비스 전환과 43건의 재처리는 시험하지 않았다.

## 네트워크 없이 검산하기

저장소 루트에서 Python 3.12 표준 라이브러리만 사용한다. 아래 명령은 저장한 파일을 읽으며 새 요청을 보내지 않는다.

```sh
python scripts/verify_experiments.py
```

[검산 코드](../scripts/verify_experiments.py)는 요청별 상태와 소요 시간, 앱 집계, 사후 예약 대조, 복원 기록을 검사한다. 마지막에 생성한 21행과 [제출 표](sli.csv)가 다르면 실패한다. [push CI](../.github/workflows/ci.yml)에서도 같은 명령을 실행한다.

| CSV 열 | 읽는 방법 |
|---|---|
| `source`, `assessment` | 이 폴더 기준 요청 파일 경로. 평시·분산은 `reference`, 피크와 장애는 각각 `peak_pass`, `failover_pass`로 구분한다. |
| `completed_in_window`, `after_window`, `last_late_ms` | 구간 내 완료 수, 종료 후 완료 수, 마지막 응답의 구간 초과 시간이다. 성공 여부는 별도로 센다. |
| `ok_within_5s`, `success_rps`, `new_reservations_tps` | 요청별 발송 후 5초 이내의 유효한 조회 200과 신규 예약 201을 센다. 성공 수와 신규 확정 수를 각각 발송 구간 길이로 나눈다. |
| `read_p95_ms`, `reserve_p95_ms` | 성공 표본을 종류별로 정렬해 올림(표본 수 × 0.95)번째 응답시간을 고른다. |
| `t1_from_exit_ms`, `t1_from_stop_ms`, `pre_exit_confirmed`, `lost_pre` | S1 전용 열이다. 같은 복구 시각까지 이탈 관측과 중단 요청에서 각각 잰 시간, 이탈 전 확정 수와 그중 유실 수다. |
