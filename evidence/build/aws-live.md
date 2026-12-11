# 시드니 AWS 배포 실행 기록

2026-12-12에 Terraform 1.11.4와 과제 전용 프로필로 실행했다.

| 단계 | 관측 결과 |
|---|---|
| 상태 저장소 | 승인된 plan `FAC23BA0` 적용. S3 버킷 및 설정 6건 추가, 변경·삭제 0건. S3 원격 상태와 잠금 연결 성공. |
| 기반 plan | `592895FB`, 추가 54건, 변경·삭제 0건. 저장한 plan으로 정책 검사 통과. |
| 기반 apply | 2개 AZ 서브넷, 내부 ALB, VPC Link, 인터페이스 엔드포인트, ECS 클러스터, ECR, 월 예산 등이 생성됐다. RDS CreateDBInstance가 HTTP 400과 `FreeTierRestrictionError`를 반환했다. 메시지는 자동 백업 보존 기간이 무료 플랜의 최대치를 초과한다는 내용이다. |
| 실패 직후 상태 | 서비스 루트의 Terraform 관리 항목 51건. 예약 DB와 ECS 웹 서비스 생성 전으로 AWS HTTPS 예약 검증은 미실행. |
| 정리 plan | `72B4C9D8`, 추가·변경 0건, 삭제 51건. S3 상태 저장소는 별도 루트로 관리한다. |
| 앱 이미지 | Linux 러너에서 예약 동작을 검사하고 같은 컨테이너 이미지를 아티팩트로 내보냈다. 내려받은 파일의 SHA-256이 GitHub의 아티팩트 해시와 일치했다. [CI 실행](https://github.com/BigSangHyeok/32203155-infra-final/actions/runs/48836605349) |
