# AWS 구축과 재생성

2026-12-12 시드니 무료 프로젝트에서 첫 배포와 destroy 후 재생성을 실행했다. 서로 다른 두 DB에서 같은 앱 이미지로 학생 가입·예약·내역 조회를 검증했다. [실제 실행 기록](../evidence/build/aws-live.md)

## 1. 계정 없이 다시 검사하기

push마다 [Infrastructure checks](../.github/workflows/ci.yml)가 실행된다. Ubuntu와 Terraform 1.11.4, TFLint 0.55.1, Python 3 환경에서는 저장소 루트에서 `bash scripts/check-infra.sh`로 같은 인프라 검사를 실행할 수 있다. **빈 작업 사본**을 사용한다. CI는 예시 변수와 가짜 자격값으로 새 plan을 만들며, 검사 결과와 TFLint 캡처만 아티팩트로 올린다. 서비스 테스트는 PostgreSQL 16과 앱 이미지를 러너 안에서 실행한다.

## 2. 실제 배포 전 준비

새 AWS 경험의 프로젝트 리전은 AWS Settings → 프로젝트 → Additional info에서 확인한다. 이 과제의 AWS CLI 프로필은 `dku-infra`, 프로젝트 리전은 시드니(`ap-southeast-2`)다. 브라우저 로그인은 `aws login --profile dku-infra --region ap-southeast-2`로 갱신한다. AWS Agent Toolkit의 설치와 스킬 카탈로그 조회에는 서비스 리전 `us-east-1`을 사용한다. GitHub의 OIDC 인증은 로컬 CLI 로그인과 별도로 준비한다. [리전 배정](https://docs.aws.amazon.com/accounts/latest/reference/project-regions.html) · [툴킷 설정](https://raw.githubusercontent.com/aws/agent-toolkit-for-aws/refs/heads/main/setup-instructions/setup.md)

이 프로젝트에서 PostgreSQL 16·`db.t4g.micro`·gp3·Multi-AZ를 실제 생성했다. 무료 실습 설정 `free_plan_lab=true`는 자동 백업을 1일 보존한다. 7일 보존을 요구하는 환경은 `false`로 지정한다. Terraform은 DB 생성 이후에 시간 요금이 발생하는 ALB와 인터페이스 엔드포인트를 생성한다.

- 시드니 리전을 사용할 실습 계정에서 무료 플랜 상태·남은 크레딧·허용 인스턴스·Multi-AZ 및 사설 연결 가능 여부를 확인한다. 예산 알림은 지출을 알려주며 강제 정지 기능은 제공하지 않는다. 무료 플랜에서 필요한 옵션이 제한되면 해당 오류를 기록하고 설계 변경을 먼저 검토한다. [무료 플랜 FAQ](https://aws.amazon.com/ko/free/free-tier-faqs/) · [지원 서비스](https://docs.aws.amazon.com/accounts/latest/reference/supported-services-sign-up-new.html)
- AWS CLI의 임시 자격 증명으로 계정을 확인한다. 장기 키를 GitHub에 등록할 필요는 없다. GitHub Actions에서 AWS를 사용할 때에는 해당 계정의 배포 역할과 GitHub OIDC 신뢰가 필요하다. 신뢰 주체는 해당 저장소의 `aws-lab` 환경, audience는 `sts.amazonaws.com`으로 한정한다. 역할에는 과제 자원 관리, 과제용 ECS 역할의 PassRole, 상태 버킷의 과제 경로 접근과 예산 관리 권한이 필요하다. 이번 실습에서는 GitHub OIDC 공급자가 없어 로컬 프로필로 Terraform을 실행했다. [GitHub의 AWS OIDC 연결](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws)
- 상태 저장소는 최초 한 번 [bootstrap](../bootstrap)에서 만든다. 예시를 `bootstrap/terraform.tfvars`에 복사해 실제 계정 번호를 넣고 아래 명령을 실행한다. 버킷은 버전 관리·저장 암호화·공개 접근 차단·TLS 전용으로 구성한다. 이 루트의 로컬 상태는 개인 보관하고 과제 제출에서 제외한다.

```sh
terraform -chdir=bootstrap init -lockfile=readonly
terraform -chdir=bootstrap plan -out=bootstrap.tfplan
terraform -chdir=bootstrap show bootstrap.tfplan
# 위 plan에 대한 운영자 확인 후
terraform -chdir=bootstrap apply bootstrap.tfplan
terraform -chdir=bootstrap output -raw bucket_name
```

- 수동 CD를 사용할 때만 저장소 환경 `aws-lab`에 변수 `BUDGET_USD`와 시크릿 `AWS_DEPLOY_ROLE_ARN`, `AWS_ACCOUNT_ID`, `TF_STATE_BUCKET`, `BUDGET_EMAIL`을 설정한다. 허용 브랜치는 main으로 제한한다. 공개 로그에 식별자가 남지 않도록 역할·프로젝트 번호·버킷 이름도 시크릿으로 관리한다. 일반 CI에는 이 값들이 필요 없다.

## 3. 수동 CD

[Reviewed AWS release](../.github/workflows/release.yml)에서 main을 선택한다. 해당 커밋의 push 검사가 성공해야 한다. 공개 요약은 변경 건수, 실행 번호와 파일의 SHA-256만 제공한다. 운영자는 S3의 비공개 경로 `campus/review/<커밋 SHA>/<단계>/<digest 또는 none>/<실행 번호>.tfplan`에서 저장된 plan을 내려받는다. foundation·destroy는 digest 입력을 비워 둔다. 실제 파일과 상태에는 민감한 값이 포함될 수 있다.

1. 권한이 있는 로컬 작업 환경에서 파일의 SHA-256을 실행 요약과 대조한다. 동일 버전의 Terraform과 공급자를 준비하고 `terraform show <저장된 plan 경로>`로 대상과 변경 내용을 직접 검토한다. Windows에서는 `Get-FileHash -Algorithm SHA256` 결과를 소문자로 변환해 사용한다.
2. 승인한 경우에만 같은 커밋·단계·digest를 선택해 `action=apply`, `plan_run`과 검토한 파일의 `plan_sha256`(소문자 64자리)을 입력한다. 파일이 바뀌면 적용이 중단된다. 자동으로 사람이 검토했는지 판별하는 기능은 없다.
3. Terraform 상세 로그는 임시 러너에만 두며 아티팩트로 내보내지 않는다. 상태·plan·개인 설정·원문 로그와 스크린샷을 공개 저장소나 제출본에 포함하지 않는다. 오류 시에는 실패 단계와 비공개 환경에서 확인한 원인을 구분해 기록한다.

| 순서 | 워크플로 입력 | 완료 기준 |
|---|---|---|
| 1 | `stage=foundation`, plan → 검토 → apply | 예산 알림, 네트워크·보안 그룹, ECR, 내부 ALB, RDS Multi-AZ, 시크릿과 역할 생성 |
| 2 | `action=image` | 해당 Git 커밋의 이미지를 ECR에 게시. 실행 요약의 `sha256:…` digest를 기록 |
| 3 | `stage=migration`, digest 입력, plan → 검토 → apply | 같은 이미지의 일회성 태스크가 스키마·테스트 행사를 준비하고 종료 코드 0 반환 |
| 4 | `stage=service`, 같은 digest, plan → 검토 → apply | DB 세대와 이미지의 마이그레이션 완료 표식 확인, Fargate 서비스 안정화, HTTPS `/ready`와 행사 목록 확인 |

기존 서비스의 새 버전도 이미지 → 마이그레이션 → 서비스 순서로 진행한다. 마이그레이션만 갱신할 때는 기존 앱을 유지한다. 서비스는 같은 이미지 digest로 롤링 교체한다. 리소스 변경·잠금 충돌로 plan이 오래됐으면 새로 plan을 생성해 검토한다.

## 4. 동작과 재생성 증빙

각 배포 직후 `python scripts/verify-live.py <HTTPS-URL>`로 준비 상태, 행사 목록, 테스트 학생 가입, 예약, 같은 예약 재시도, 내 예약 1건을 확인한다. 실행마다 새 실습 학생이 한 좌석을 사용한다.

### 이 실습의 로컬 실행 환경

Windows에서는 AWS CLI의 브라우저 로그인 프로필 `dku-infra`를 사용했다. Terraform 1.11.4의 S3 backend에서 로그인 세션을 갱신하도록 AWS 설정 파일에 아래 보조 프로필을 두고 PowerShell에서 `$env:AWS_PROFILE='tf-dku-live'`로 실행한다. `aws.exe`는 PATH에 있거나 실제 설치 경로를 사용해야 한다. 원격 상태 키는 `campus/terraform.tfstate`, 리전은 `ap-southeast-2`, backend 옵션은 `encrypt=true`와 `use_lockfile=true`다.

```ini
[profile tf-dku-live]
region = ap-southeast-2
credential_process = aws.exe configure export-credentials --profile dku-infra --format process
```

GitHub OIDC 없이 이미지를 준비할 때는 `Infrastructure checks`를 수동 실행한다. 성공한 실행의 `campus-web-<Git SHA>` 아티팩트를 내려받아 GitHub의 SHA-256을 대조한다. 압축을 풀면 Docker 이미지 `campus-web.tar`가 들어 있다. 시드니 ECR에 로그인한 뒤 `crane push campus-web.tar <ECR 저장소>:<Git SHA>`로 게시하고 `crane digest`로 확인한 값을 마이그레이션·서비스 plan에 사용한다. 재생성할 때도 같은 아티팩트를 새 ECR에 게시한다.

### 검증 순서

1. AWS에서 첫 배포가 성공하면 루트 URL에서 테스트 학생 가입 → 행사 예약 → 내역 확인까지 실행한다. 담당자 계정명은 `organizer`이며 해당 비밀번호는 실습 계정의 Secrets Manager에서 조회한다. 빈 신청 좌석, 타 학생 내역 분리, 정상 태스크 수와 두 AZ 배치를 기록한다. 캡처의 IP·계정·시크릿은 가린다.
2. 테스트 데이터만 있는지 확인하고 필요한 증빙을 보관한다. main의 같은 커밋에서 `stage=destroy`의 plan을 검토한 뒤 apply한다. RDS·백업·저장된 예약·ECR 이미지까지 삭제하는 실습 구성이다. bootstrap 상태 버킷은 재현 실험 사이에 유지된다. 워크플로는 서비스 루트의 state가 비었는지 확인한다.
3. 같은 커밋으로 3절을 반복한다. ECR도 새로 만들므로 이미지를 다시 게시하고 반환된 digest를 쓴다. 두 번째 HTTPS 준비 응답과 새 예약 확인, 두 실행 번호를 보관한다. 이전 데이터 복구는 별도의 백업·복구 실험에서 검증한다.
4. 검증이 끝난 실습 인프라는 검토한 destroy plan으로 정리한다. 재생성 성공 여부와 비용은 실제 실행 결과로 기록한다.
