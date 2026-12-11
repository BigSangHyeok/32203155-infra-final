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
