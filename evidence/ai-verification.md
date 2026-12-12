# AI 제안을 검증하고 수정한 사례

과제 작성자가 제시한 문제는 학과 단체 대화방과 여러 홈페이지에 흩어진 행사 정보를 찾기 어렵다는 점이었다. 단국대 학생을 대상으로 하고 성능·확장과 가용성을 우선한다는 조건에서 출발했다. [사전 지침](../AGENTS.md)에 따라 실제 자원을 만들거나 지울 때는 운영자가 Terraform plan을 검토하고 승인했다.

OpenAI Codex에 [수치 목표](https://github.com/BigSangHyeok/32203155-infra-final/commit/02e8217)와 [이중화·요청 흐름 설계](https://github.com/BigSangHyeok/32203155-infra-final/commit/8cd73bd)를 먼저 문서화하도록 했다. 이후 Terraform과 예약 앱을 구현하고 시험 코드를 작성하도록 했다. [작업별 기록](../ai-log.md)에서 단계마다 무엇을 확인했는지 추적할 수 있다.

| 검증 대상 | 확인 방법 |
|---|---|
| Terraform 변경 | [검사 스크립트](../scripts/check-infra.sh)에서 fmt·validate·TFLint를 실행하고 오프라인 plan에 정책을 적용했다. 정상 입력과 위반 입력을 모두 시험했다. |
| 예약 동작 | [배포 후 응답](measurements/aws-smoke.json)과 [예약 확인 화면](measurements/aws-confirmed.png)을 대조했다. [마지막 한 자리 경합](s1/web2-last-seat.json)도 별도로 확인했다. |
| 보고서 수치 | [측정 전 판정 기준](https://github.com/BigSangHyeok/32203155-infra-final/blob/8103112/docs/EXPERIMENTS.md)에 따라 [요청별 기록과 복원 원장](README.md)에서 수치를 다시 계산했다. |

## 1. 정상적인 1일 백업 설정을 정책이 거부했다

**가정과 발견** — [이전 P2 검사](https://github.com/BigSangHyeok/32203155-infra-final/blob/96ffd95/terraform/policy/check_plan.py)는 무료 실습 변수가 불리언 `True`일 때만 백업 1일을 허용했다. 명령줄에서 값을 지정하자 저장한 plan JSON에는 문자열 `"true"`가 들어갔다. 따라서 Multi-AZ와 백업 1일이 모두 설정돼 있어도 일반 기준인 7일을 요구했다.

**같은 입력으로 재검증** — 예시 변수와 가상 이미지 digest를 사용해 Terraform 1.11.4로 오프라인 서비스 plan을 만들었다. `offline_plan=true`, `stage=service`, `-var=free_plan_lab=true`를 사용했고 추가 60건, 변경·삭제 0건이었다. 같은 JSON을 두 검사기에 전달했다.

| 검사기 | 관측 결과 |
|---|---|
| 수정 전 `96ffd95` | 종료 코드 1. `P2 aws_db_instance.events: Multi-AZ and at least 7 day(s) of backups required` |
| [수정 후](../terraform/policy/check_plan.py) | 종료 코드 0. 불리언 참과 문자열 `"true"`를 명시적으로 허용했다. |

[수정 커밋](https://github.com/BigSangHyeok/32203155-infra-final/commit/95001ca) · [수정 후 CI](https://github.com/BigSangHyeok/32203155-infra-final/actions/runs/48938329591/job/150516960583) · [정책 시험](../terraform/policy/test_rules.py)

불리언과 문자열 두 형식 모두에서 무료 실습 1일은 통과하고, 일반 설정 1일은 거부되고 7일은 통과했다. 이 검사는 정책 코드의 판정을 다룬다. 최초 배포에서 AWS가 무료 플랜의 백업 7일을 거부한 사건은 [별도 배포 기록](../ai-log.md#오류와-수정)에 남겼다.

## 2. 짧은 시험 뒤 예약 대조 중 연결이 끊겼다

**가정과 발견** — 부하 도구는 유휴 시간이 10초 이내면 연결을 재사용했다. 로컬 Flask 검사는 통과했으나 [Gunicorn에서 실패한 작업](https://github.com/BigSangHyeok/32203155-infra-final/actions/runs/48941557873/job/150527510206)에서는 5초 시험을 마치고 잔여석을 조회할 때 `http.client.RemoteDisconnected`가 발생했다. 예약 성공 직후 대조가 끊기면 내역과 잔여석의 일치 여부를 판정할 수 없다.

**수정과 재시험** — [연결 처리 수정](https://github.com/BigSangHyeok/32203155-infra-final/commit/931b09a)에서 응답을 읽은 시점에 마지막 사용 시간을 갱신하고 유휴 연결 재사용 상한을 1초로 줄였다. 예약 POST는 자동 재시도하지 않았다. [재실행한 작업](https://github.com/BigSangHyeok/32203155-infra-final/actions/runs/48941752081/job/150528161058)에서 조회 20건과 신규 예약 5건이 모두 성공했고, 확정 5건과 잔여 995석을 확인했다.

[회귀 시험](../tests/test_measurement.py)은 5초간 쓰지 않은 연결을 한 번 닫고 다시 열며 직후의 조회에서는 같은 연결을 쓰는지 검사한다. 이 모의 시험은 실제 Gunicorn 실행 기록을 보완한다.

## 3. Windows에서 만든 잠금 파일로 Linux 검증에 실패했다

**가정과 발견** — 같은 provider 버전을 고정하면 Linux에서도 검증될 것으로 예상했다. [첫 CI](https://github.com/BigSangHyeok/32203155-infra-final/actions/runs/48830810888/job/150144432381)에서 초기화 이후 `validate`가 AWS 6.25.0과 random 3.7.2의 패키지 해시 불일치로 중단됐다.

**수정과 재시험** — [두 플랫폼의 해시를 기록](https://github.com/BigSangHyeok/32203155-infra-final/commit/84ef09b)한 후 [Linux CI](https://github.com/BigSangHyeok/32203155-infra-final/actions/runs/48831469732/job/150146725617)에서 두 Terraform 루트의 검증이 통과했고 TFLint 지적은 0건이었다.

## 추가 점검 범위

[초기 기록](../ai-log.md#오류와-수정)의 plan 검사 중 `KeyError`는 당시 실패 로그가 남아 있지 않다. [정책 시험](../terraform/policy/test_rules.py)에 `values`가 빠진 입력 두 가지를 구성했다. 검사 대상이 아닌 리소스는 예외 없이 처리했고, DB의 필수 설정을 확인할 수 없을 때는 P1과 P2가 모두 거부했다. 이 결과로 확인한 범위는 현재 코드의 동작이다.
