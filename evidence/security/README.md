# 보안·DevSecOps 점검

2026-12-12에 커밋 [e63efc5](https://github.com/BigSangHyeok/32203155-infra-final/commit/e63efc5a0738528e4b45cb23303023ac206499f7)를 기준으로 검사했다. [GitHub Actions 실행](https://github.com/BigSangHyeok/32203155-infra-final/actions/runs/48968626918)에서 세 작업이 모두 성공했다. 제출본에서 읽을 수 있도록 [검사 출력](ci.txt)에 해당 로그를 발췌했다.

## 접근 제어와 최소 권한

| 요청 주체 | 허용 범위 | 확인 근거 |
|---|---|---|
| 외부 사용자 | API Gateway HTTPS 443 → VPC Link → 내부 ALB HTTP 80 → 사설 웹 태스크 HTTP 8080 | [공개 진입점과 리스너](../../terraform/ingress.tf) · [보안 그룹](../../terraform/network.tf) |
| 앱·마이그레이션 | 앱 보안 그룹에서 원본 DB의 TCP 5432로 연결한다. 서버 인증서를 `verify-full`로 검증한다. AWS 서비스에는 ECR·로그·시크릿 전용 인터페이스 엔드포인트 및 S3 게이트웨이를 통해 443으로 나간다. | [태스크 설정](../../terraform/service.tf) · [네트워크](../../terraform/network.tf) |
| 복구 검증 태스크 | 복구 실험 시 별도 보안 그룹에서만 복원 DB의 5432에 접근한다. 공인 IP와 수신 규칙이 없고 기존 웹 트래픽을 받지 않는다. | [복원 전용 규칙](../../terraform/recovery.tf) |
| ECS 실행 역할 2개 | 앱 이미지를 읽고 해당 로그 그룹에 기록한다. 웹은 예약·담당자 시크릿, 마이그레이션은 예약·RDS 관리자 시크릿만 읽는다. | [실행 권한 및 컨테이너 주입](../../terraform/service.tf) |
| 앱 런타임 역할 | 실행 역할과 분리했다. 별도 AWS 권한 정책을 연결하지 않았다. PostgreSQL은 관리자 대신 `booking`으로 사용한다. | [테이블과 열 권한](../../app/schema.sql) · [SQL 권한 테스트](../../tests/service.py) |
| 학생·행사 담당자 | 행사 목록은 공개한다. 미인증 예약과 개인 내역은 401, 학생의 행사 등록·수정과 다른 학과의 제한 행사 신청은 403이다. 가입 입력으로 담당자 권한을 지정할 수 없다. | [앱 검사](../../app/server.py) · [PostgreSQL 통합 시험](https://github.com/BigSangHyeok/32203155-infra-final/actions/runs/48968626918/job/150614084389) |

**수정한 부분** — 기존 ECS 역할 3개의 신뢰 정책은 서비스 주체만 지정했다. [ECS 역할 지침](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/task-iam-roles.html)에 맞춰 `aws:SourceAccount`와 시드니 ECS의 `aws:SourceArn`을 함께 요구하도록 변경했다. 토큰 발급 작업인 `ecr:GetAuthorizationToken`만 [ECR 권한 표](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonelasticcontainerregistry.html)에 따라 모든 리소스에 허용하며, 실제 이미지 읽기 대상은 과제 ECR로 한정했다.

**검증 범위** — [서비스 plan 검사](../../terraform/policy/test_access.py)는 역할 3개의 신뢰 조건과 TCP 수신 규칙 4개의 이름·포트, 서브넷 공인 IP 할당 여부를 검사했다. 빈 상태의 plan에서 아직 결정되지 않은 보안 그룹 ID는 Terraform 코드의 참조 관계로 대조했다. 이전 AWS 실험은 신뢰 조건 추가 전 수행했다. 이번 변경의 실제 역할 인수와 수동 CD의 OIDC 연결은 AWS에서 시험하지 않았다.

## 정적 분석과 자동화

| 검사 | 실제 확인 결과 | 조치 |
|---|---|---|
| Terraform 1.11.4 · TFLint 0.55.1 | bootstrap과 terraform 모두 fmt·validate 성공, 기본 Terraform 규칙 지적 0건 | 수정·보류 대상 0건. [기존 결과 캡처](../build/tflint.png)와 [이번 실행 로그](ci.txt)를 함께 보관했다. |
| [정책 P1~P4](../../terraform/policy/check_plan.py) | 기반·마이그레이션·서비스·복원·S2·S1 두 구성의 오프라인 plan 7개 통과. DB 공개·암호화 해제 등 [정책 위반 7건](../../terraform/policy/test_rules.py) 모두 거부 | 백업 1일·7일 선택에 쓰이는 불리언과 문자열 입력 6개 조합을 재검증했다. |
| 접근 제어 회귀 시험 | 기본 서비스 plan에서 신뢰 조건 삭제와 인터넷 전체 수신 허용을 각각 주입한 복사본 2개 모두 거부 | 실제 네트워크나 역할은 변경하지 않았다. |
| [push CI](../../.github/workflows/ci.yml) | Git 전체 이력·현재 파일 검사, Terraform 검사, PostgreSQL 통합 시험 성공 | CI는 읽기 권한으로 실행한다. 실제 설정이나 상태가 있는 폴더에서는 오프라인 검사를 중단한다. |
| [수동 CD](../../scripts/release.sh) | 상세 plan이 공개 로그에 출력될 가능성이 있어 원문을 임시 러너로 분리했다. 공개 요약에는 plan 건수·실행 번호·해시만 남긴다. | [모의 시험](../../tests/test-release.sh)에서 실행 번호 오류, 해시 누락, 승인 후 파일 변경을 거부하고 일치한 파일만 한 번 통과시켰다. 실제 적용 전에는 [운영자가 원본을 검토](../../docs/DEPLOY.md)한다. |

## 시크릿과 라이선스

- **저장소** — [Gitleaks 8.30.1](https://github.com/gitleaks/gitleaks/releases/tag/v8.30.1)로 이 시점의 Git 이력 30개 커밋과 체크아웃을 각각 검사해 탐지 0건을 확인했다. 15개 PNG 경로 중 내용이 같은 파일을 제외한 13개를 눈으로 대조했다. 실제 접속 IP·접속 키·프로젝트 번호가 보이는 캡처는 찾지 못했다. 구성도의 사설 CIDR은 설계값이다.
- **보관** — [데이터 설정](../../terraform/data.tf)에서 RDS가 관리자 암호를 관리하고 임의로 생성한 앱·담당자 암호를 Secrets Manager에 저장한다. [Terraform 상태와 plan](https://developer.hashicorp.com/terraform/language/manage-sensitive-data)에 값이 남을 수 있다. [상태 버킷](../../bootstrap/main.tf)은 공개 접근 차단·암호화·버전 관리·TLS 전용 정책을 적용한다. 실제 tfvars, 로컬 상태, 저장 plan, 개인 도구 폴더는 [Git 제외 목록](../../.gitignore)에 둔다. 버전 관리된 상태의 이전 버전도 비공개로 보관한다.
- **앱** — 학생 암호는 해시로 저장한다. 세션 원문은 Secure·HttpOnly·SameSite=Strict 쿠키로 발급하고 DB에는 해시를 저장한다. 로그아웃 후 이전 쿠키로 개인 내역을 조회하면 401임을 확인했다.
- **출처** — Python 직접 import, 프론트엔드 잠금 파일, 도구와 액션을 [라이선스 표](../../THIRD_PARTY.md)와 대조했다. Boto3·Botocore·Werkzeug, Scheduler, 검사 도구와 액션의 버전·출처를 보완했다. 배포 화면의 [라이선스 고지](../../app/public/licenses.txt)도 확인했다.
- **한계** — 학과는 가입자가 직접 입력한다. 학교 재학 여부 검증은 없으며, VPC Link부터 웹까지는 내부 HTTP다. 실험에서는 태스크를 구분하기 위해 응답에 호스트 이름을 담아 사설 주소가 유추될 수 있다. 상용화 시 학교 인증 연동, 내부 TLS, 진단 헤더 제거가 필요하다. 최종 PDF와 ZIP은 생성 후 다시 검사한다.

## 재검사 방법

실제 설정을 복사하지 않은 새 체크아웃에서 아래 명령을 실행한다. 이력 검사는 전체 커밋을 내려받은 Git 저장소에서만 가능하다. ZIP은 별도 폴더에 풀어 `gitleaks dir`로 검사하고, 화면·PDF는 글자와 그림을 직접 확인한다.

```bash
gitleaks git --redact=100 --log-opts='--all --full-history -m' .
gitleaks dir --redact=100 .
bash scripts/check-infra.sh
bash tests/test-release.sh
```
