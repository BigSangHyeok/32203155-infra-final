# 시드니 AWS 배포 실행 기록

2026-12-12에 Terraform 1.11.4와 과제 전용 프로필로 실행했다.

| 단계 | 관측 결과 |
|---|---|
| 상태 저장소 | 승인된 plan `FAC23BA0` 적용. S3 버킷 및 설정 6건 추가, 변경·삭제 0건. S3 원격 상태와 잠금 연결 성공. |
| 기반 plan | `592895FB`, 추가 54건, 변경·삭제 0건. 저장한 plan으로 정책 검사 통과. |
| 기반 apply | 2개 AZ 서브넷, 내부 ALB, VPC Link, 인터페이스 엔드포인트, ECS 클러스터, ECR, 월 예산 등이 생성됐다. RDS CreateDBInstance가 HTTP 400과 `FreeTierRestrictionError`를 반환했다. 메시지는 자동 백업 보존 기간이 무료 플랜의 최대치를 초과한다는 내용이다. |
| 실패 직후 상태 | 서비스 루트의 Terraform 관리 항목 51건. 예약 DB와 ECS 웹 서비스 생성 전으로 AWS HTTPS 예약 검증은 미실행. |
| 첫 시도 정리 | 승인된 `72B4C9D8` 적용 결과 51건 삭제, 추가·변경 0건. 서비스 루트의 상태 목록이 비었음을 확인했다. 별도 S3 상태 저장소는 유지했다. |
| 무료 플랜 재시도 | 자동 백업을 1일로 설정하고 Multi-AZ를 유지했다. RDS 생성 후 ALB·인터페이스 엔드포인트를 생성한다. 빈 서비스 상태에서 새 실제 기반 plan `A91CE805`는 추가 54건, 변경·삭제 0건으로 정책 검사를 통과했다. [수정 후 CI](https://github.com/BigSangHyeok/32203155-infra-final/actions/runs/48837652530) |
| 앱 이미지 | Linux 러너에서 예약 동작을 검사하고 같은 컨테이너 이미지를 아티팩트로 내보냈다. 내려받은 파일의 SHA-256이 GitHub의 아티팩트 해시와 일치했다. [CI 실행](https://github.com/BigSangHyeok/32203155-infra-final/actions/runs/48836605349) |
| ECR 및 RDS | 앱 이미지를 시드니 ECR에 게시했다. digest는 `sha256:4436271228072673ddfedb4c3b46f824c63e63d014e5ea0a6f87a1b128ceb838`이다. RDS API에서 PostgreSQL 16.13, Multi-AZ, 20 GiB gp3, 암호화, 비공개 접근, 자동 백업 1일을 확인했다. |
| 상태 복구 | DB 생성 대기 중 임시 인증 만료로 S3 쓰기가 실패했다. 종료된 작업의 잠금 소유자와 상태 계보를 대조하고 최신 로컬 복구 상태를 S3에 복원했다. 실제 DB 고유 ID를 대조한 뒤 교체 표시를 해제했다. 자동 갱신 프로필로 만든 재개 plan `7729A63E`는 추가 11건, 변경·삭제 0건이며 DB를 유지한다. |

## 첫 서비스 배포

- 재개 plan 적용으로 11건을 추가했다. 시드니 Fargate 마이그레이션 태스크가 종료 코드 0으로 끝난 뒤 웹 서비스 plan `D182EC74`로 5건을 추가했다.
- AWS API에서 웹 태스크 2개가 각각 `ap-southeast-2a`, `ap-southeast-2c`에 배치됐고 ALB 대상 2개가 모두 `healthy`임을 확인했다. RDS는 `available`, Multi-AZ, 백업 1일이었다. DB 고유 ID의 SHA-256 앞 12자리는 `6D134A9E0DF6`이다.
- [HTTPS 검사](../../scripts/verify-live.py)에서 준비·행사 목록 200, 학생 가입 201, 영화 상영회 예약 201, 같은 예약 재시도 200, 내 예약 1건을 확인했다.
- 검증 후 작성한 삭제 plan `17D34F7F`의 서비스 관리 항목은 60건이다. 추가 및 변경은 0건이다.

![첫 AWS 배포의 실제 캠퍼스 행사 예약 화면](live-one.png)
