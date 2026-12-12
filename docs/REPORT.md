# 단국대학교 캠퍼스 행사 예약 — 인프라 설계 및 구축 보고서

## 서비스 소개

주 사용자는 교내 행사에 참여하려는 단국대학교 학생이다. 학과 단체 채팅방에서 본 공지를 다시 찾거나 단과대·학교 행사의 신청 일정을 비교하려면 여러 채널을 오가야 한다. 행사 담당자가 일정과 신청 조건을 한곳에 등록하면, 학생은 주최 단위와 날짜로 행사를 찾고 같은 화면에서 참여 대상·정원·접수 시간을 확인한 뒤 예약할 수 있다.

## 우선순위와 수치 목표

| 순위 | 선택 이유 | 검증 목표 |
|---|---|---|
| 1. 성능·확장 | 선착순 행사 접수가 열리면 같은 행사 조회와 예약이 짧은 시간에 몰린다. | 접수 첫 1분간 초당 요청 50건(조회 40건·예약 10건)을 처리한다. 응답시간 p95는 조회 500ms 이하, 예약 1초 이하로 유지하고 서버 오류·타임아웃 비율은 전체 요청의 1% 미만으로 한다. |
| 2. 가용성 | 접수 시간이 정해져 있어 서버 한 대의 중단도 학생의 신청 기회에 영향을 준다. | 접수 중 앱 서버 1대를 중단한 뒤 30초 이내에 정상 서버에서 조회와 예약이 모두 성공해야 한다. 장애 전에 확정된 예약의 유실은 0건이어야 한다. |

반복 조회가 많은 행사 목록과 상세 설명은 캐시하고, 예약 확정 시에는 DB에서 정원을 다시 검사한다. 조회 부하를 줄이면서 초과 예약을 막기 위해 예약 쓰기에는 검증 시간을 허용한다. 앱 서버 이중화에 드는 추가 비용은 접수 중단 시간을 줄이기 위해 감수한다.

## 요구사항

- **학생**은 행사명·주최 단위(학과·단과대·학교)와 날짜로 행사를 찾고 예약 결과와 본인의 예약 내역을 확인할 수 있어야 한다.
- **행사 담당자**는 본인이 담당하는 행사의 일정·참여 대상·정원·접수 기간을 등록하고 수정할 수 있어야 한다. 학생은 다른 학생의 예약 내역을 열람할 수 없어야 한다.
- **예약 처리**는 접수 기간 안에 행사별로 학생당 한 건만 확정한다. 마지막 한 자리에 여러 명이 동시에 신청해도 확정 인원은 정원을 넘지 않아야 한다. 매진이면 사유를 안내하고 동일한 예약을 재시도하면 기존 확정 결과를 반환한다.

## 규모 가정과 산정 근거

부하 시험은 여러 학과에 동시에 공지한 선착순 행사 한 건을 기준으로 한다. 아래는 로그인과 정적 파일 전송을 제외하고 행사 API에만 부하를 주는 시험용 가정이다.

| 가정 | 산정 근거 |
|---|---|
| 신청 시도 학생 600명 | 6개 학과에 각각 200명씩 공지가 도달하고, 그중 절반이 신청한다고 가정한다. 6 × 200 × 50% = 600명이다. |
| 학생당 API 요청 5건 | 행사 목록 조회 1회, 상세 조회 1회, 접수 전 상세 새로고침 2회, 예약 신청 1회로 잡는다. 총 3,000건 중 조회는 2,400건, 예약은 600건이다. |
| 분산 접속 5 RPS, 접수 피크 50 RPS | 같은 3,000건이 10분에 고르게 들어오면 초당 5건이다. 선착순 접수 첫 1분에 집중되는 조건에서는 초당 50건이며, 조회 40건과 예약 10건으로 나누어 시험한다. |

## 인프라 설계

**단국티켓은 AWS 시드니의 두 가용 영역(AZ)에 웹 태스크를 분산하고, 모든 예약을 하나의 RDS PostgreSQL 쓰기 경로에서 확정한다.** [초기 설계](https://github.com/BigSangHyeok/32203155-infra-final/blob/8cd73bdd2e47ca6817324a07c599e6aab7ccc729/docs/REPORT.md#인프라-설계)의 API Gateway → VPC Link → 내부 ALB → ECS Fargate → RDS Multi-AZ 구조를 유지했다.

[draw.io 편집 원본(XML)](architecture.xml)에는 **서비스 구성**, **조회와 예약**, **배포와 재생성** 세 탭이 있다. 아래 그림은 같은 파일에서 내보냈다.

### 초기 계획과 구현의 차이

| 항목 | 초기 계획 | 구현과 이유 |
|---|---|---|
| 리전 | 서울 | 프로젝트에 지정된 시드니(`ap-southeast-2`)를 사용했다. 한국에서 측정할 때는 클라이언트 왕복 시간과 서버 처리 시간을 구분한다. |
| DB와 생성 순서 | 자동 백업 7일, 기반 자원 함께 생성 | 무료 플랜에서 7일 설정이 거절되어 실습은 1일로 조정했다(`free_plan_lab=true`). Multi-AZ와 암호화는 유지했다. DB 생성 실패 시 불필요한 비용을 줄이기 위해 RDS가 준비된 뒤 ALB와 인터페이스 엔드포인트 4개를 만든다. |
| 웹 화면 | 앱 컨테이너가 화면과 API 제공 | React·TypeScript 화면을 Vite로 빌드해 같은 Flask 이미지에 포함한다. Node.js는 빌드 단계에서만 쓴다. 웹 서버나 공개 주소는 추가하지 않았다. |
| 확장 | 접수 전 최소 태스크 수를 미리 올리고 접수 후 복구 | 현재는 2개로 시작해 평균 CPU 60%를 목표로 2~4개 사이에서 자동 확장한다. 예약 시각에 맞춘 사전 확장은 구현하지 않았다. |
| 배포 | 기반 생성 후 이미지 빌드·게시, DB 준비 후 서비스 배포 | GitHub Actions에서 이미지를 미리 검증하고 로컬에서 ECR에 게시했다. 운영자가 단계별 Terraform plan을 검토한 뒤 적용했다. |

**검증 범위** — [시드니 배포·삭제·재생성 기록](../evidence/build/aws-live.md)은 화면 개편 전 이미지 기준이다. 이후 추가한 [React 화면](../README.md#예약-화면)은 로컬 브라우저에서, 새 앱 이미지와 예약 동작은 [CI](https://github.com/BigSangHyeok/32203155-infra-final/actions/runs/48920936153)에서 확인했다. 두 번째 실습도 종료해 서비스 자원을 삭제했고 별도 S3 상태 버킷을 보존했다.

### 전체 구성과 접근 경로

![시드니의 사설 서브넷 6개와 두 AZ의 Fargate 태스크, RDS 주 DB 및 대기 DB, 모니터링과 사설 연결](diagrams/service.png)

| 경로 | 구현 |
|---|---|
| 학생·담당자 → 서비스 | 공개 진입점은 API Gateway HTTP API의 기본 HTTPS 주소다. 브라우저는 같은 출처에서 화면과 API를 사용한다. Flask는 DB에 저장된 세션 해시와 만료 시각을 검사하므로 다른 태스크에서도 로그인이 유지된다. 행사 수정과 개인 예약 조회는 요청자의 권한을 확인한다. |
| 진입점 → 앱 → DB | `10.42.0.0/16` VPC의 두 AZ(기본값 `apse2-az1`, `apse2-az2`)에 진입·앱·DB용 사설 서브넷을 각각 둔다. 외부 TLS는 API Gateway에서 종료한다. 보안 그룹은 직전 계층에서 오는 VPC Link → ALB(80), ALB → 앱(8080), 앱 → DB(5432) 통신을 허용한다. DB 연결은 `verify-full`로 인증서와 호스트 이름을 검사한다. |
| 태스크 → AWS 서비스 | 웹·마이그레이션용 실행 역할과 앱 런타임 역할을 분리한다. ECR API·ECR DKR·CloudWatch Logs·Secrets Manager에는 두 앱 서브넷의 인터페이스 엔드포인트(443)로 접근한다. 이미지 계층은 S3 게이트웨이 엔드포인트를 거친다. 태스크와 DB에 공인 IP가 없고 NAT도 쓰지 않는다. |
| 운영자 → AWS 관리 API | 운영자는 과제용 프로필의 임시 자격 증명으로 Terraform을 실행한다. 앱에 SSH 포트를 열지 않는다. 암호화·버전 관리·잠금이 적용된 S3 상태 저장소는 서비스와 분리한다. |

**구현 코드** — [네트워크와 보안 그룹](../terraform/network.tf) · [API와 ALB](../terraform/ingress.tf) · [ECS와 실행 역할](../terraform/service.tf) · [RDS](../terraform/data.tf) · [상태 저장소](../bootstrap)

**설계 참고** — [프로젝트 리전](https://docs.aws.amazon.com/accounts/latest/reference/project-regions.html) · [VPC Link 지원 AZ](https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-vpc-links-v2.html) · [사설 통합](https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-develop-integrations-private.html) · [ECR 사설 연결](https://docs.aws.amazon.com/AmazonECR/latest/userguide/vpc-endpoints.html) · [ECS 목표 추적](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/target-tracking-create-policy.html)

### 요청 처리와 예약 정합성

![공개 조회 캐시, 잔여석과 개인 내역 조회, 기존 예약과 신규 신청을 구분하는 처리 순서](diagrams/reservation.png)

- **조회 목표 40 RPS** — 공개 목록과 상세 설명을 태스크별로 최대 256개, 30초간 캐시한다. 목록 키는 주최 단위·날짜·검색어·정렬·페이지, 상세 키는 행사 ID다. 행사 등록·수정 시 처리한 태스크의 캐시를 비운다. 다른 태스크에는 최대 30초 동안 이전 정보가 남을 수 있다. 잔여석과 내 예약은 매번 DB에서 읽는다.
- **예약 목표 10 RPS** — 로그인 확인 후 `SELECT … FOR UPDATE`로 행사 행을 잠근다. 기존 예약이면 확정 결과를 다시 돌려준다(200). 신규 신청자가 대상 학과에 속하지 않으면 403, 접수 기간이 아니거나 매진이면 409를 반환한다. 통과하면 예약 추가와 확정 인원 증가를 한 트랜잭션으로 커밋한다(201). 복합 기본 키 `(event_id, student_id)`가 중복을 막고 `reserved BETWEEN 0 AND capacity` 제약이 초과 예약을 방지한다.
- **분산과 확장** — 내부 ALB는 정상 태스크에 라운드로빈으로 요청을 분산한다. 태스크당 0.5 vCPU·1 GiB와 최대 5개의 DB 연결을 사용한다. 태스크를 늘리면 동시에 처리할 수 있는 조회가 늘지만, 같은 행사에 대한 예약은 하나의 행 잠금을 기다린다. 접수 첫 1분의 처리량과 p95는 부하 시험에서 검증할 목표다.

[화면 빌드](../app/Dockerfile) · [조회·예약 API](../app/server.py) · [DB 제약과 권한](../app/schema.sql) · [동시 예약 시험](../tests/service.py)

### 단일 장애점과 복구 범위

| 장애 지점 | 정상 경로가 유지되거나 복구되는 방식 | 남는 제약 |
|---|---|---|
| 앱 태스크 한 개 | 두 AZ에서 동시에 요청을 받는다. ALB는 행사 테이블 조회까지 수행하는 `/ready`를 5초 간격으로 확인하고 2회 연속 실패한 대상을 제외한다. ECS는 태스크를 보충하고 AZ 간 균형을 복원한다. | 전환 중 요청이 실패할 수 있다. **30초는 남은 태스크에서 조회·예약이 재개되는 목표**다. 새 태스크 기동 시간은 따로 기록한다. [ALB 상태 확인](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/target-group-health-checks.html) · [ECS AZ 재분배](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/service-rebalancing.html) |
| 진입 경로 또는 AZ 하나 | VPC Link와 내부 ALB를 두 AZ에 걸쳐 구성한다. 한 AZ를 잃으면 다른 AZ의 앱이 요청을 받는다. 주 DB까지 영향을 받으면 DB 전환도 필요하다. | 남은 AZ의 앱 용량이 한계다. 전체 리전 장애는 복구 범위 밖이다. |
| DB 호스트 또는 데이터 손상 | RDS Multi-AZ DB 인스턴스는 다른 AZ에 동기식 대기 DB를 둔다. 장애 시 대기 DB가 승격되면 앱은 같은 엔드포인트로 새 연결을 맺는다. 데이터 오삭제 시에는 자동 백업(무료 실습 1일, 일반 설정 7일)으로 별도 DB에 시점 복원하는 방안을 둔다. | 대기 DB는 조회를 분담하지 않으며 전환 중에는 새 예약을 확정할 수 없다. 실습의 `destroy`는 자동 백업도 삭제하므로 재생성 시험에서는 빈 DB를 사용했다. [RDS Multi-AZ](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/Concepts.MultiAZSingleStandby.html) · [시점 복원](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_PIT.html) |

### 배포 흐름과 구현 대조

![GitHub Actions 검사, 로컬 Terraform 배포, 서비스 삭제와 재생성 후 예약 재검증](diagrams/release.png)

1. **검사와 이미지 준비** — [GitHub Actions CI](../.github/workflows/ci.yml)가 push마다 Terraform 형식·유효성, TFLint, 단계별 plan 정책, PostgreSQL 예약 동작과 컨테이너를 검사한다. 수동 실행 시 검증한 이미지도 저장한다. 실습에서는 내려받은 아티팩트의 SHA-256을 확인했다.
2. **기반과 DB 준비** — `foundation`으로 ECR과 RDS 등 기반을 생성하고 검증한 이미지를 ECR에 게시한다. `migration`에서는 해당 이미지의 digest로 일회성 Fargate 태스크를 등록해 [migrate.py](../app/migrate.py)를 실행한다. 현재 버전은 기존 행사에 장소 열(`venue`)도 추가한다.
3. **웹 배포** — DB 준비 태스크의 종료 코드가 0이면 같은 digest로 `service`를 적용한다. 이후 버전 교체 시 ECS는 정상 태스크 최소 100%, 전체 최대 200%로 롤링 배포한다. 배포 회로 차단기가 실패를 감지하면 직전 성공 배포가 있을 때 롤백한다.

실습에서는 GitHub OIDC가 구성되지 않아 로컬 Terraform으로 배포했다. [수동 CD 워크플로](../.github/workflows/release.yml)를 사용하는 경우에는 [배포 스크립트](../scripts/release.sh)가 DB 고유 ID·커밋·이미지 digest가 일치하는 S3 마이그레이션 완료 표식을 추가로 확인한다.

| 도식의 항목 | 확인한 근거 |
|---|---|
| 두 AZ와 부하 분산 | [두 배포 기록](../evidence/build/aws-live.md)에서 웹 태스크가 서로 다른 AZ에 1개씩 배치됐고 ALB의 두 대상 모두 `healthy`였다. |
| 예약과 재생성 | 첫 배포의 서비스 자원 60건을 삭제하고 기반 54건, DB 준비 1건, 웹 서비스 5건을 다시 생성했다. DB 고유 ID는 바뀌었고 이미지 digest는 같았다. 두 번 모두 예약 201, 재시도 200, 내역 1건을 확인했다. |
| 모니터링 | 앱은 요청 ID·경로·상태 코드·캐시 적중 여부·요청 처리 시간(`elapsed_ms`)을 기록하고 CloudWatch Logs에 7일간 보관한다. ALB의 1분간 `HealthyHostCount` 최솟값이 2 미만이면 경보 상태가 된다. 외부 알림과 DB 트랜잭션만의 시간 측정은 설정하지 않았다. |
| 데이터 보호 | 실습 DB는 암호화한 gp3 20 GiB와 Multi-AZ를 사용했다. 웹 앱은 전용 DB 사용자 `booking`으로 접속하며, 스키마 변경 권한이 필요한 마이그레이션만 별도 자격 증명을 쓴다. |

### 대안과 선택 근거

| 검토한 대안 | 선택과 감수한 점 |
|---|---|
| Solid Cloud VM에 웹·LB·DB 직접 구성 | 수업 환경과 같아 호스트를 직접 관찰하기 쉽다. 이번 설계는 독립 AZ 두 곳의 배치와 DB 자동 전환을 Terraform으로 명시할 수 있는 AWS를 선택했다. Fargate로 호스트 패치 부담을 줄이는 대신 호스트 수준 제어가 줄고, ALB·Multi-AZ DB·사설 엔드포인트의 운영 시간만큼 비용이 든다. 구축 전에 예산 알림을 설정하고 실습 종료 후 자원을 정리한다. |
| 공유 Redis 캐시 | 공유 캐시는 태스크 간 중복 조회와 캐시 무효화를 줄이는 데 유리하다. 초기 피크의 조회 40 RPS에는 로컬 캐시를 먼저 적용한다. 캐시 서비스 운영 비용을 줄이는 대신 태스크마다 첫 조회가 발생하고 갱신 반영 시각에 차이가 생긴다. |
| 단일 AZ DB + 백업 | 비용을 줄일 수 있지만 주 DB 장애 시 복원이 끝날 때까지 접수가 중단될 수 있다. 예약의 연속성을 위해 동기식 대기 DB를 선택하고 추가 인스턴스 비용과 커밋 지연을 감수한다. |

강의 내용은 **W1 환경·구성 선택, W2 서브넷·포트·접근 경로, W3 장애 영역과 DB 이중화, W4 L7 분산·상태 확인, W5 캐시·수평 확장, W6 로그·지표·롤링 배포·백업, W7 최소 권한·망 분리·시크릿 관리**에 반영했다. 시나리오 카드와 상세 측정 절차는 기본 환경을 구축한 뒤 4단계에서 작성한다.

## Terraform 구축과 코드 점검

서비스 인프라는 [terraform](../terraform), S3 상태 버킷과 그 설정은 [bootstrap](../bootstrap)에서 관리한다. VPC·서브넷·보안 그룹·ALB·Fargate 서비스·RDS와 스토리지를 Terraform으로 정의했다. 컴퓨팅은 호스트를 직접 관리할 필요가 없는 Fargate를 사용한다. 콘솔에서 수동으로 생성한 인프라 예외는 없다.

| 평가 항목 | 결과와 증빙 |
|---|---|
| 서비스 동작 | Linux 러너에서 앱 이미지를 빌드하고 PostgreSQL 16에 스키마를 두 번 적용했다. 학생 가입, 담당자 행사 등록·수정, 일반 학생의 수정 권한 제한, 캐시 HIT, 마지막 한 자리에 대한 동시 신청(201 한 건·409 한 건), 중복 재시도, 개인 내역 분리가 통과했다. React 화면에서 예시 행사 표시도 확인했다. [서비스 테스트](../tests/service.py) · [실행 로그](https://github.com/BigSangHyeok/32203155-infra-final/actions/runs/48936893669) |
| 변수·형식·유효성 | 두 루트 모두 Terraform 1.11.4로 `fmt -check -recursive`와 `validate`를 통과했다. 오류·경고는 각각 0건이다. 입력은 `variables.tf`, 출력은 `outputs.tf`로 분리하고 변수 파일은 `terraform.tfvars.example`만 제공한다. [검사 결과](../evidence/build/validate.txt) |
| 정적 분석 및 조치 | TFLint 0.55.1의 기본 Terraform 규칙으로 두 루트를 검사했다. 성공 실행의 지적·미조치 항목은 0건이다. 첫 Linux CI에서 Provider 체크섬 불일치가 별도로 발견되어 Linux·Windows 해시를 잠금 파일에 추가했다. 이후 읽기 전용 잠금 파일로 초기화·검증이 통과했다. [검사 출력](../evidence/build/tflint.txt) |
| Policy as Code | 저장 plan을 `terraform show -json`으로 변환해 P1 비공개·암호화 DB, P2 Multi-AZ·자동 백업(초기 설계 7일, 무료 실습 1일), P3 내부 ALB·태스크 공인 IP 금지, P4 앱 확장 범위 2~4개를 검사했다. 빈 상태에서 기반 54개, 마이그레이션 55개, 전체 서비스 60개 생성 계획이 각각 통과했다. 전체 plan의 복사본에서 7개 위반 조건을 각각 주입했고 모두 거절됐다. [정책 코드](../terraform/policy/check_plan.py) · [정책 시험 결과](../evidence/build/service.txt) |
| 파이프라인 | [push CI](../.github/workflows/ci.yml)는 [검사 스크립트](../scripts/check-infra.sh)로 형식·유효성·TFLint·정책을 자동 검사한다. push로 인프라를 변경하지 않는다. 실습에서는 운영자가 plan을 확인한 뒤 로컬에서 적용했다. [수동 CD](../.github/workflows/release.yml)는 별도 실행 시 검토한 plan의 실행 번호가 필요하다. |
| 배포와 재현성 | 시드니 첫 배포의 서비스 관리 항목 60건을 삭제하고 빈 상태를 확인했다. 같은 Terraform으로 54+1+5건을 재생성했다. DB 고유 ID는 달라졌고 앱 이미지 digest는 같았다. 두 배포 모두 학생 가입·예약 201, 중복 재시도 200, 내역 1건이었다. 웹 태스크 2개가 서로 다른 AZ에서 실행됐고 ALB 대상 2개가 정상이었다. [실제 실행 기록과 두 화면](../evidence/build/aws-live.md) · [재현 절차](DEPLOY.md) |

![GitHub Actions에서 실행한 TFLint 결과](../evidence/build/tflint.png)

### 안내서 3쪽 재검증

- **재현성** — 배포 기록의 plan 11건과 보관본의 SHA-256 앞 8자리가 일치했다. 두 웹 배포와 두 삭제 plan의 관리 대상 주소 60개가 동일했다. 두 삭제 plan에 남은 DB 고유 ID의 지문은 달랐고 웹·마이그레이션 이미지 digest는 같았다.
- **정책 오류와 조치** — Terraform 1.11.4에서 `-var=free_plan_lab=true`로 만든 plan은 입력값을 문자열로 남겨 1일 백업을 잘못 거절했다. P2가 불리언과 문자열을 구분해 읽도록 수정했다. [입력 조합 6개](../terraform/policy/test_rules.py)로 두 표현 모두 무료 실습 1일을 허용하고 일반 설정 1일은 거절하며 7일은 허용하는지 검증했다.
- **비용과 정리** — S3 상태 저장소를 먼저 만들고, 서비스에서는 월 예산의 80%를 초과할 때 알리는 설정을 RDS보다 먼저 적용했다. 두 번째 환경도 검증 후 60건을 삭제했다. 시드니에서 과제 VPC·RDS·ALB·ECS 클러스터·ECR·HTTP API와 예산이 각각 0건임을 재확인했다. 다음 실습용 S3 상태 버킷은 보존했다.
- **제출 파일** — [Git 제외 규칙](../.gitignore)과 Git 추적 파일로 만든 시험용 압축본에서 실제 tfvars·state·저장 plan·백엔드 설정 파일이 제외됨을 확인했다. 최종 제출 ZIP은 제작 시 다시 검사한다.
