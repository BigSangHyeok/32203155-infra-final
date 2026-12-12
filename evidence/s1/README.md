# S1 측정 자료와 검산 방법

[시나리오와 결과](../../scenarios/S1.md) · [실험 절차](../../docs/EXPERIMENTS.md#s1-실행-절차) · [검산 화면](verification.png) · [시간 비교](timeline.svg)

## 원자료

2026년 12월 12일 시드니에서 실행한 4회분이다. 회차마다 웹 태스크 한 개에 [ECS StopTask](https://docs.aws.amazon.com/AmazonECS/latest/APIReference/API_StopTask.html)를 한 번만 요청했다. 가입, 예열, 사전 예약, 마지막 한 자리 경합, 종료 후 검증은 본 부하와 분리했다.

| 구성·회차 | HTTP 응답 | ALB 대상 상태 | ECS·예약 이력 | 앱 로그 | 태스크 CPU | 검산 기준 |
|---|---|---|---|---|---|---|
| web2-1 | [요청 900건](web2-1/samples.csv) | [초별 관측](web2-1/targets.csv) | [상태와 이력](web2-1/control.json) | [집계](web2-1/application.json) | [표본](web2-1/cpu.json) | [요약](web2-1/summary.json) |
| web2-2 | [요청 900건](web2-2/samples.csv) | [초별 관측](web2-2/targets.csv) | [상태와 이력](web2-2/control.json) | [집계](web2-2/application.json) | [표본](web2-2/cpu.json) | [요약](web2-2/summary.json) |
| web3-1 | [요청 900건](web3-1/samples.csv) | [초별 관측](web3-1/targets.csv) | [상태와 이력](web3-1/control.json) | [집계](web3-1/application.json) | [표본](web3-1/cpu.json) | [요약](web3-1/summary.json) |
| web3-2 | [요청 900건](web3-2/samples.csv) | [초별 관측](web3-2/targets.csv) | [상태와 이력](web3-2/control.json) | [집계](web3-2/application.json) | [표본](web3-2/cpu.json) | [요약](web3-2/summary.json) |

- [배포 기록](deployment.json)과 [경보 이력](alarm.json)은 실험에 필요한 필드만 추렸다. [2개 구성](web2-cloudwatch.json)과 [3개 구성](web3-cloudwatch.json)의 CloudWatch 지표는 회차를 포함하는 분 단위 구간이다. 예열·사후 확인도 섞일 수 있다. 빈 배열은 해당 구간에 반환된 값이 없다는 뜻이다.
- [2개 구성](web2-last-seat.json)과 [3개 구성](web3-last-seat.json)에서 마지막 한 자리를 두 학생이 동시에 신청했다. 201과 409가 한 번씩 나왔고, 성공한 학생이 재요청했을 때 200과 함께 기존 예약 한 건만 남았다.
- 태스크는 매회 새로 A(중단), B·C(기존), R(교체)로 바꿨다. 학생 번호는 1~180의 회차 내 순번이다. 실주소, AWS 프로젝트·태스크 식별자, 자격 증명, 요청 ID와 세션은 제외했다.

[정리 기록](deployment.json)의 `after_service_destroy`는 서비스 삭제 직후, `final_inventory`는 다시 생긴 성능 로그 그룹까지 정리한 후의 수량이다. S3 상태 버킷 1개를 보존했다.

## 서버 기록 대조

[애플리케이션 로그](web3-2/application.json)는 CloudWatch Logs Insights에서 각 회차 발송 시작부터 182초까지 조회했다. 대상은 목록·상세 GET과 예약 POST다. 180초 경계 직전에 보낸 응답을 포함하고 준비 및 사후 검증 경로는 제외했다. 마지막 회차는 수집 지연으로 첫 조회에서 861건이 보였다. 재조회해 899건을 확인했다.

```text
fields method, route, status, elapsed_ms
| filter (route = "/api/events" and method = "GET")
    or (route = "/api/events/<int:event_id>" and method = "GET")
    or (route = "/api/events/<int:event_id>/reserve" and method = "POST")
| stats count(*) as requests, pct(elapsed_ms, 95) as p95_ms,
    avg(elapsed_ms) as mean_ms, max(elapsed_ms) as max_ms by method, status
```

마지막 회차의 [요청별 기록](web3-2/samples.csv)에서 `offset_ms=169400`인 상세 조회가 502다. [ALB 지표](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/load-balancer-cloudwatch-metrics.html)의 `HTTPCode_ELB_502_Count`와 [HTTP API 지표](https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-metrics.html)의 `5xx`가 09:22 UTC 구간에 각각 1건이었다. 계층별로 같은 실패를 관측할 수 있으므로 합산하지 않았다. 분 단위 대조만으로 개별 연결의 종료 원인은 알 수 없다.

## 오프라인 검산

저장소 루트에서 Python 3.12 표준 라이브러리만 사용한다. 아래 명령은 AWS에 접속하거나 태스크를 중단하지 않는다.

```sh
python tests/test_s1.py -v
python scripts/s1_report.py --detail
```

1. [검산 코드](../../scripts/s1_report.py)가 200ms 간격의 [요청 일정](../../scripts/experiment_schedule.py), 시작·종료 시각과 응답 상태를 확인한다. 조회 성공은 200과 유효한 행사, 예약 성공은 201과 해당 행사 확정을 뜻한다. 앱 로그의 메서드·상태별 건수와 대조한다. 앱 식별자가 없는 502는 [마지막 회차의 분 단위 지표](web3-2/gateway.json)에서 같은 분의 ALB 502·ALB 5xx·API 5xx 건수가 모두 일치해야 통과한다. 클라이언트 집계에는 실패로 남긴다.
2. [집계 코드](../../scripts/s1_stats.py)가 관측값에서 T0·T1과 교체 시점을 다시 구한다. 모든 `*_ms`는 밀리초다. `start_utc`에 상대 시각을 더하면 실제 시각이 된다. 한 PC의 단조 시계로 경과 시간을 쟀다. ALB는 약 1초마다, ECS는 조회 후 3초를 기다렸다가 다시 관측했다. 실제 상태 변화는 직전 관측과 현재 관측 사이에 있다.
3. `control.json`의 `counts`는 학생 순서대로 사후에 조회한 해당 행사 예약 건수다. 예약에 성공한 학생 집합과 대조하고 명단 합계가 `1,000 − remaining`인지 확인한다. 별도 사전 예약을 각 태스크에서 확인한 결과는 `shared_before`와 `shared_after`에 있다.
4. `--detail`은 중단 요청 이후 B·C의 첫 조회와 첫 예약이 모두 완료되기까지의 시간, 연속한 두 예약 완료 사이의 최대 간격, 요청부터 이탈까지의 시간, 정상 대상 수가 줄어든 시간을 출력한다. 이 보조 지표는 3구간 연속 성공을 요구하는 T1과 조건이 다르다.
5. [Container Insights 성능 로그](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/Container-Insights-reference-performance-logs-ECS.html)의 Task 항목으로 `100 × CpuUtilized / CpuReserved`를 계산한다. 시작부터 180초 안에 표시된 B·C의 분 단위 표본을 같은 가중치로 평균한다. T0 이후 R 편입 전 시각에 해당하는 값은 따로 출력한다. 분 단위 값은 짧은 교체 구간만의 CPU를 나타내지 않는다.

[검산 화면](verification.png)은 공개한 원자료와 검산 명령 출력을 묶은 로컬 화면이다. 실험 재실행은 [실행 도구](../../scripts/s1_run.py)와 실제 AWS 배포가 필요하다.
