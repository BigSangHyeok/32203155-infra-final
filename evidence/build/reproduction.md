# 단국티켓 재현성 검증

2026년 12월 12일에 공개 저장소의 추적 파일만 새 폴더에 풀어 검사했다. 실제 운영 자격 증명, 기존 상태, `node_modules`는 가져오지 않았다. [재현 명령](../../docs/DEPLOY.md) · [Linux 실행 결과](https://github.com/BigSangHyeok/32203155-infra-final/actions/runs/48973931118) · [검사 로그 발췌](replay.txt)

## 어디까지 다시 확인했는가

| 검증 환경 | 관측한 결과 |
|---|---|
| Windows의 새 복사본 | Terraform 1.11.4와 로컬 공급자 미러로 두 루트의 잠금 파일을 읽어 초기화했다. fmt·validate 통과, TFLint 0.55.1 지적 0건. Node.js 24.14.0에서 `npm ci`와 `npm run build` 성공. Vite가 lucide-react의 `use client` 지시문 경고를 출력했다. |
| [Ubuntu 인프라 검사](https://github.com/BigSangHyeok/32203155-infra-final/actions/runs/48973931118/job/150630860800) | 빈 러너에서 두 루트 초기화 및 코드 검사, 7개 plan과 정책 위반 7개·접근 제어 위반 2개 검사, 변경된 배포 파일 거부 시험 통과 |
| [Ubuntu 예약 서비스](https://github.com/BigSangHyeok/32203155-infra-final/actions/runs/48973931118/job/150630861067) | PostgreSQL 16에 스키마를 2회 적용했다. 같은 앱 이미지로 권한·캐시·마지막 한 자리 동시 신청(201·409), 재시도 200, 내역 분리, Chrome 행사 표시를 확인했다. 5초간 조회 20건과 예약 5건 성공, 995석 남음 |
| Python 3.12 검산 | 일정·측정·장애·복원·비용 시험 21개 통과. [부하 시험 21회](../sli.csv), 복원 원장 48건, [월 비용 네 경우](../cost/monthly.csv)가 저장한 결과와 일치 |

첫 [Linux 실행](https://github.com/BigSangHyeok/32203155-infra-final/actions/runs/48973754082/job/150630283956)에서 스키마와 예약 시험이 통과한 직후 웹 준비 요청이 연결 초기화 오류로 끝났다. [수정한 검사](../../scripts/check-service.sh)는 앱 컨테이너의 실행 여부를 확인하면서 읽기 전용 `/ready`만 최대 16회 시도한다. 재시험에서는 두 번째 확인에서 응답했다. 예약 실패를 숨기는 자동 재시도는 없다.

## 빈 상태의 plan과 실제 적용 순서

[검사 코드](../../tests/test_architecture.py)는 각 plan을 독립적으로 읽고, 계획한 자원 집합과 설정을 비교한다. 아래 숫자는 서비스 Terraform 루트의 관리 항목 수다. 상태 버킷용 별도 루트 6건은 제외했다.

| 구성 | 빈 상태에서 생성 | 실제 배포에서 확인한 변화 |
|---|---:|---|
| 기반 | 54 | 네트워크·RDS·ECR·ALB·HTTP API·예산 등 |
| 마이그레이션 | 55 | 기반에 마이그레이션 태스크 정의 1건 추가. 일회성 태스크의 종료 코드 0 확인 |
| 기본 서비스 | 60 | 웹 태스크 정의·서비스·확장 대상·정책·경보 5건 추가 |
| S2 최소 3개 | 60 | [증설 기록](../s2/deployment.json)에서 자동 확장 하한 2→3 한 건만 변경 |
| S1 최소 2개 / 3개 | 각각 61 | [성능 로그](../s1/deployment.json) 1건과 Container Insights 설정. 확장 하한만 바꿔 재시험 |
| 시점 복원 | 69 | [별도 DB와 검증 경로](../recovery/deployment.json) 9건 추가. 원본을 교체하지 않음 |

빈 상태에서 웹 3개를 만들 때는 초기 희망 수와 하한이 모두 3이다. 실행 중인 서비스의 희망 수는 자동 확장이 관리한다. [Terraform](../../terraform/service.tf)의 `ignore_changes = [desired_count]` 때문에 실제 증설 plan은 하한만 변경했다. S1에서 삭제 뒤 다시 생긴 성능 로그 1건은 별도로 정리했다.

## 기존 배포와 현재 코드의 차이

1. [화면 개편 전 실습](aws-live.md)에서 서비스 60건을 삭제해 상태가 비었음을 확인했다. 같은 이미지로 54+1+5건을 다시 만들었다. 두 DB의 고유 ID 지문은 달랐고 두 차례 모두 가입 201·예약 201·재시도 200·내역 1건을 확인했다.
2. 개편 후 [기준](../measurements/deployment.json)·[S2](../s2/deployment.json)·[S1](../s1/deployment.json)·[복원](../recovery/deployment.json)의 웹 상태 12건에서 동일한 이미지 digest, 두 AZ, 정상 대상 2개 또는 3개를 확인했다. `git rev-parse 95001ca:app HEAD:app`의 두 결과가 `82d16df982f863e0f19d87fd92386e7f59cac90f`로 같았다. 이 값은 앱 소스 트리의 식별자다. 새로 빌드한 컨테이너의 바이트 단위 동일성은 보장하지 않는다.
3. 첫 재생성 코드 [96ffd95](https://github.com/BigSangHyeok/32203155-infra-final/tree/96ffd95), 복원 코드 [63347ba](https://github.com/BigSangHyeok/32203155-infra-final/tree/63347ba), 이번 기본 구성의 빈 상태 plan을 비교했다. 같은 예시 입력과 0으로 채운 이미지 digest를 써서 `stage=service`로 만들었다. 세 plan의 자원 주소 60개가 같았다. `resource_changes[].address`를 정렬하고 각 줄 끝에 LF를 붙인 UTF-8의 SHA-256은 다음과 같다.

```text
bcb2d1c82833d2fd59bb4f33cdcae8e3d4f6ae81d60e7b0b5297e508eb40baf5
```

주소가 같아도 설정은 달라질 수 있다. `change.after`에서 확인 가능한 필드를 별도로 대조했다. 첫 재생성 코드 대비 클러스터에 모니터링 기본값 `disabled`가 명시됐고, 복원 실험 이후에는 [세 ECS 역할의 신뢰 정책](../../terraform/service.tf)에 프로젝트 번호와 시드니 ECS ARN 조건이 추가됐다. [현재 정책과 거부 시험](../../terraform/policy/test_access.py)을 확인했다. 이번 검증에서 AWS 자원을 생성하거나 삭제하지 않았다. 강화한 역할로 실제 태스크가 시작되는지와 GitHub OIDC 배포는 미검증이다.

## 구성도와 구현

[원본(XML)](../../docs/architecture.xml)에는 서비스 구성, 조회와 예약, 배포와 재생성 도식이 들어 있다. 자동 검사는 각 도식의 노드 참조와 주요 연결 방향을 확인한다. 아래 표는 도식과 실제 코드를 대조한 결과다.

| 그림 | 대조한 내용 |
|---|---|
| [서비스 구성](../../docs/diagrams/service.png) | [사설 서브넷 6개와 보안 그룹](../../terraform/network.tf), [VPC Link·내부 ALB](../../terraform/ingress.tf), 웹 2~4개와 CPU 60%, [암호화 Multi-AZ DB](../../terraform/data.tf). 기본 서비스 그림에 S1 전용 로그와 임시 복원 DB는 포함하지 않았다. |
| [조회와 예약](../../docs/diagrams/reservation.png) | [API](../../app/server.py)는 목록과 상세를 30초간 캐시하고 잔여석과 개인 내역은 DB에서 읽는다. 예약은 행사 행을 잠그고 기존 예약을 먼저 확인한다. [복합 기본 키](../../app/schema.sql)와 [동시 신청 시험](../../tests/service.py)을 함께 확인했다. |
| [배포와 재생성](../../docs/diagrams/release.png) | [push 검사](../../.github/workflows/ci.yml), 수동 실행에서 이미지 반출, 로컬에서 검토한 plan 적용과 [마이그레이션](../../app/migrate.py), 예약 재검증 순서를 대조했다. 개편 후 AWS 확인 범위를 그림에 반영했다. |
