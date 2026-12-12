# AWS 구축과 재생성

2026-12-12 시드니 무료 프로젝트에서 첫 배포와 destroy 후 재생성을 실행했다. 서로 다른 두 DB에서 같은 앱 이미지로 학생 가입·예약·내역 조회를 검증했다. [실제 실행 기록](../evidence/build/aws-live.md)

## 1. AWS 자격 증명 없이 다시 검사하기

제출 ZIP을 새 폴더에 풀거나 [공개 저장소](https://github.com/BigSangHyeok/32203155-infra-final)를 새로 복제한다. **모든 명령은 README가 있는 루트에서 시작한다.** 숨김 파일인 두 `.terraform.lock.hcl`을 유지한다. Terraform은 기본 구성에서도 [복원 검사 파일](../scripts/recovery_probe.py)을 참조하므로 `terraform/`만 복사하면 plan이 실패한다.

**Python 3.12만 필요한 검사**는 외부 통신 없이 실행된다. 아래 명령에서 `python`이 Python 3.12를 가리켜야 한다.

```sh
python tests/test_architecture.py
python scripts/verify_experiments.py
python scripts/monthly_cost.py --check
```

아키텍처 도식 3개의 연결 관계와 배포 관측 12건, 부하 시험 21회, 복원 원장 48건, 월 비용 네 가지 경우를 검사한다. [수치별 원자료](../evidence/README.md)

**인프라와 서비스 검사**는 Ubuntu, Bash, Python 3.12, Terraform 1.11.4, TFLint 0.55.1, Docker Engine(리눅스 컨테이너), curl, OpenSSL을 사용한다. 최초 실행에는 공급자·이미지·패키지·인증서 다운로드를 위한 인터넷 연결이 필요하다. 실제 배포용 설정과 상태가 없는 별도 복사본에서 실행한다.

```sh
bash scripts/check-infra.sh
bash tests/test-release.sh
bash scripts/check-service.sh
```

| 검사 | 성공 기준 |
|---|---|
| [인프라](../scripts/check-infra.sh) | 두 루트 fmt·읽기 전용 잠금 파일로 init·validate·TFLint 통과. 예시 입력으로 빈 상태에서 만든 7개 plan과 구성도 검사 성공. 정책 위반 7개·접근 제어 위반 2개 거부 |
| [수동 배포 모의 시험](../tests/test-release.sh) | 가짜 저장소와 명령으로 실행 번호·해시 검사를 통과한 파일만 적용하고 변경된 파일은 거부 |
| [예약 서비스](../scripts/check-service.sh) | 앱 이미지 빌드, PostgreSQL 16 스키마 2회 적용, 예약·권한·캐시·마지막 좌석 동시 신청 검증, 5초간 25건 성공 |

서비스 검사는 임시 비밀번호를 생성하고 웹만 루프백 임의 포트에 연다. 종료 시 생성한 컨테이너와 임시 DB 볼륨은 정리하고 로컬 이미지와 `.evidence-work/`의 측정 결과는 남긴다. Docker가 없는 PC에서는 [push CI](../.github/workflows/ci.yml)의 `booking` 작업을 확인한다. CI는 Chrome에서 예시 행사가 화면에 나타나는지도 검사한다.

인프라 검사의 `offline_plan=true`는 예시 자격값과 가상 이미지 digest를 쓴다. **검사에서 만든 plan을 실제 배포에 사용하지 않는다.** CI에는 검사 결과와 TFLint 캡처만 올린다. [재현 결과와 한계](../evidence/build/reproduction.md)

## 2. 실제 배포 전 준비

이 과제의 AWS CLI 프로필은 `dku-infra`, 프로젝트 리전은 시드니(`ap-southeast-2`)다. 브라우저 로그인은 `aws login --profile dku-infra --region ap-southeast-2`로 갱신한다. Windows에서는 아래 [로컬 실행 환경](#이-실습의-로컬-실행-환경)의 자동 갱신 프로필을 먼저 설정해 bootstrap에도 사용한다. GitHub의 OIDC 인증은 로컬 CLI 로그인과 별도로 준비한다. [리전 배정](https://docs.aws.amazon.com/accounts/latest/reference/project-regions.html)

이 프로젝트에서 PostgreSQL 16·`db.t4g.micro`·gp3·Multi-AZ를 실제 생성했다. 무료 실습 설정 `free_plan_lab=true`는 자동 백업을 1일 보존한다. 7일 보존을 요구하는 환경은 `false`로 지정한다. Terraform은 DB 생성 이후에 시간 요금이 발생하는 ALB와 인터페이스 엔드포인트를 생성한다.

- AWS Settings → View all projects → Overview → Additional Info → Region에서 시드니를 확인한다. AWS Settings → Billing에서 무료·유료 플랜과 지출 현황, 남은 크레딧을 점검한다. 예산 알림은 지출을 알려주며 강제 정지 기능을 제공하지 않는다. 허용 인스턴스·Multi-AZ 및 사설 연결 가능 여부를 확인하고, 필요한 옵션이 제한되면 해당 오류를 기록하고 설계 변경을 먼저 검토한다. [무료 플랜 FAQ](https://aws.amazon.com/ko/free/free-tier-faqs/) · [지원 서비스](https://docs.aws.amazon.com/accounts/latest/reference/supported-services-sign-up-new.html)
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

## 3. GitHub에서 수동 배포하기

이 절은 OIDC를 구성한 프로젝트용이다. 실제 실습처럼 로컬 프로필을 사용하는 경우 2절의 상태 버킷을 준비하고 4절의 로컬 절차를 따른다. 두 경로의 상태 키는 같으므로 동시에 실행하지 않는다.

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

GitHub OIDC 없이 이미지를 준비할 때는 `Infrastructure checks`를 수동 실행한다. 성공한 실행의 `campus-web-<Git SHA>` 아티팩트를 내려받아 ZIP의 SHA-256을 GitHub 표시값과 대조한다. 압축을 풀면 Docker 이미지 `campus-web.tar`가 들어 있다. 워크플로의 보관 기간은 1일이다. 같은 이미지로 재생성하려면 두 배포를 마칠 때까지 원본을 저장소 밖에 보관한다.

### 로컬에서 빈 서비스 상태로 배포하기

PowerShell 7.4 이상과 위 프로필을 사용한다. 1절과 다른 새 복사본에서 [서비스 예시](../terraform/terraform.tfvars.example)를 `terraform/terraform.tfvars`로 복사하고 AWS 프로젝트 번호, 수신 이메일과 월 예산을 입력한다. 예시는 10 USD, 실제 실습은 100 USD였다. 기본값은 웹 2개, 추가 모니터링 꺼짐, 복원 DB 없음, 무료 실습 백업 1일이다. `offline_plan`은 기본값 `false`를 유지한다.

```powershell
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$env:AWS_PROFILE = 'tf-dku-live'
$bucket = terraform -chdir=bootstrap output -raw bucket_name
@'
terraform {
  backend "s3" {}
}
'@ | Set-Content -Encoding utf8NoBOM -LiteralPath terraform/backend_override.tf
terraform -chdir=terraform init -input=false -lockfile=readonly "-backend-config=bucket=$bucket" `
  -backend-config="key=campus/terraform.tfstate" -backend-config="region=ap-southeast-2" `
  -backend-config="encrypt=true" -backend-config="use_lockfile=true"
```

이미 구축된 버킷을 다른 PC에서 재사용한다면 `bootstrap`을 다시 만들지 말고 위 블록의 `$bucket` 할당에 관리자가 확인한 버킷 이름을 사용한다. 기존 원격 상태가 있다면 `terraform -chdir=terraform state list`로 조회한다. 기존 서비스 자원이 보이거나 권한 오류 등으로 상태를 확인할 수 없으면 초기 구축 절차를 중단한다. 기존 서비스에 `stage=migration`을 그대로 적용하면 웹이 삭제될 수 있다.

아래 블록으로 한 번에 한 단계의 plan만 만든다. 첫 단계는 `foundation`이다. 이후 단계는 표의 완료 조건을 확인한 뒤 `$stage`를 바꾸고, 해당 이미지의 실제 `sha256:…` 값을 `$digest`에 설정해 다시 실행한다.

```powershell
$stage = 'foundation'
$digest = ''
$argsForPlan = @("-var=stage=$stage", "-out=$stage.tfplan")
if ($stage -ne 'foundation') { $argsForPlan += "-var=image_digest=$digest" }
terraform -chdir=terraform plan -input=false @argsForPlan
terraform -chdir=terraform show -json "$stage.tfplan" | python terraform/policy/check_plan.py
terraform -chdir=terraform show "$stage.tfplan"
```

정책을 통과하고 **운영자가 해당 plan을 확인한 다음에만** `terraform -chdir=terraform apply "$stage.tfplan"`을 실행한다. plan과 출력 원문은 비공개로 보관한다.

| 적용한 단계 | 다음 단계로 넘어가는 조건 |
|---|---|
| `foundation` | `terraform -chdir=terraform output -raw repository_url`로 저장소를 확인한다. 시드니 ECR 인증 후 `crane push campus-web.tar <저장소>:<Git SHA>`로 게시하고 `crane digest <저장소>:<Git SHA>` 결과를 기록한다. |
| `migration` | 아래 명령으로 같은 이미지의 일회성 태스크를 실행한다. 실패 목록이 비고 마이그레이션 컨테이너의 종료 코드가 0이어야 한다. |
| `service` | 같은 digest로 웹을 생성한다. 두 AZ의 대상이 모두 정상인지 확인하고 `python scripts/verify-live.py (terraform -chdir=terraform output -raw service_url)`로 새 예약과 재시도를 검증한다. |

```powershell
# migration 적용 직후에만 실행
New-Item -ItemType Directory -Force -Path .evidence-work | Out-Null
terraform -chdir=terraform output -json migration_request > .evidence-work/migration.json
$cluster = (Get-Content -Raw .evidence-work/migration.json | ConvertFrom-Json).cluster
$run = aws ecs run-task --cli-input-json file://.evidence-work/migration.json --output json | ConvertFrom-Json
if ($run.failures.Count -or $run.tasks.Count -ne 1) { throw 'ECS task failed to start' }
$task = $run.tasks[0].taskArn
aws ecs wait tasks-stopped --cluster $cluster --tasks $task
$result = aws ecs describe-tasks --cluster $cluster --tasks $task --output json | ConvertFrom-Json
$migration = @($result.tasks[0].containers | Where-Object { $_.name -eq 'migration' })
if ($migration.Count -ne 1 -or $migration[0].exitCode -ne 0) { throw 'Check the migration logs' }
```

### 검증 순서

1. AWS에서 첫 배포가 성공하면 루트 URL에서 테스트 학생 가입 → 행사 예약 → 내역 확인까지 실행한다. 담당자 계정명은 `organizer`이며 해당 비밀번호는 실습 계정의 Secrets Manager에서 조회한다. 빈 신청 좌석, 타 학생 내역 분리, 정상 태스크 수와 두 AZ 배치를 기록한다. 캡처의 IP·계정·시크릿은 가린다.
2. 테스트 데이터만 있는지 확인하고 증빙을 보관한다. 3절에서는 워크플로 입력 `stage=destroy`를 쓴다. 로컬에서는 `terraform -chdir=terraform plan -destroy -out=destroy.tfplan`과 `terraform -chdir=terraform show destroy.tfplan`으로 대상부터 확인한다. RDS·백업·예약·ECR 이미지가 삭제된다. 운영자가 삭제 plan을 승인한 후에만 `terraform -chdir=terraform apply destroy.tfplan`을 실행한다. 서비스 루트의 `terraform -chdir=terraform state list` 출력이 비어 있는지 확인한다. 별도 bootstrap 버킷은 유지한다.
3. 같은 커밋에서 선택했던 배포 경로를 반복한다. 로컬에서는 보관한 tar를 새 ECR에 다시 게시하고 이전 digest와 대조한다. GitHub의 `action=image`는 새 ECR에 태그가 없으면 이미지를 다시 빌드한다. 같은 소스라도 다시 빌드한 이미지의 digest는 달라질 수 있다. 두 DB의 `database_resource_id` 지문과 양쪽 HTTPS 예약 결과를 비교한다. 이전 데이터 복구는 별도 백업·복구 시험에서 검증한다.
4. 검증이 끝난 실습 인프라는 검토한 destroy plan으로 정리한다. 재생성 성공 여부와 비용은 실제 실행 결과로 기록한다.
