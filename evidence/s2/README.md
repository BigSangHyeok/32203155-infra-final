# S2 측정 자료

2026-12-12 · 한국 PC → AWS 시드니 · [실험 결과와 대응 결정](../../scenarios/S2.md) · [재현 방법](../../docs/EXPERIMENTS.md#s2-비교-절차)

## 회차별 자료

| 구분 | 요청별 측정값 | 회당 시험 조건 |
|---|---|---|
| N 평시 | [N1](N1.csv) | 웹 2개, 60명, 조회 240건·예약 60건 |
| A 기준 | [A1](A1.csv) · [A2](A2.csv) · [A3](A3.csv) | 웹 2개, 600명, 조회 2,400건·예약 600건 |
| B 증설 | [B1](B1.csv) · [B2](B2.csv) · [B3](B3.csv) | 웹 3개, A와 같은 요청 일정 |
| C 연결 대조군 | [C1](C1.csv) · [C2](C2.csv) · [C3](C3.csv) | 웹 2개, A와 같은 요청 일정, 클라이언트 연결 12개 사전 준비 |

- [회차별 비교표](comparison.csv)에는 각 60초의 집계와 추정 비용이 들어 있다. [실행 요약](runs.json)에 UTC 시작 시각·상태 코드·캐시·익명 태스크별 건수·정합성 대조 결과를 남겼다. 학생 순번과 태스크 이름은 각 실행에서만 유효하다. 연결 정보와 요청 ID는 공개본에서 제외했다.
- 개별 CSV의 `offset_ms`는 예정 발송 시점, `start_ms`와 `end_ms`는 회차 시작 기준 실제 시각이다. `duration_ms`는 응답 본문 수신까지, `connect_ms`는 그중 새 연결 수립에 사용한 시간이다. 재사용은 0으로 표시했다. DNS·TCP·TLS 각각의 시간은 분리하지 않았다. `response_bytes`는 본문 길이다.
- [배포 상태](deployment.json)는 Terraform plan 식별용 해시 앞 8자, RDS와 ECS 배치, 태스크 이미지, 정상 대상 수, 확장 범위를 보여 준다. [CloudWatch 원본 지표 발췌](cloudwatch.csv)는 시험과 겹치는 UTC 1분 단위로 모았다. CPU·메모리는 1분 평균, 정상 대상은 최소, DB 연결은 최대, ALB 지연은 p95(초)다. DB CPU 크레딧은 5분 단위다. 누락 표본은 빈칸으로 남겼다. 경계에 걸친 분에는 준비·검증 요청도 포함된다.
- [서버 로그 집계](server.json)는 실제 시작 시각부터 종료 직후까지 각 회차의 행사 목록·상세 GET과 예약 POST만 추렸다. 앱의 `elapsed_ms`와 메시지 길이를 합산·집계했다. 첫 1초의 구분은 클라이언트에서 요청을 시작한 시각을 기준으로 했다.

저장소 루트에서 `python scripts/s2_report.py`를 실행하면 AWS에 연결하지 않고 요청 일정, p95, 처리량, 예약 정합성 집계, 서버 로그 건수와 비용 계산을 [비교표](comparison.csv)와 대조한다. [부하 발생 코드](../../scripts/measure.py) · [검산 코드](../../scripts/s2_report.py) · [실험 코드 변경](https://github.com/BigSangHyeok/32203155-infra-final/commit/8fe6956)

![요청 표본과 CloudWatch 로그를 집계하고 검산한 화면](verification.png)

## 비용 계산 범위

아래 값은 실행 당시 [AWS 공개 가격표](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/using-the-aws-price-list-bulk-api-fetching-price-list-files-manually.html)의 시드니 리전 첫 사용량 구간을 기준으로 한 USD 추정액이다. [단가와 SKU·가격표 버전](rates.json)을 고정했다. 무료 한도·크레딧·세금·할인은 적용하지 않았다. 실제 청구서의 금액은 사용한 시간과 과금 단위에 따라 달라진다.

| 항목 | 60초당 계산 |
|---|---|
| [Fargate](https://aws.amazon.com/fargate/pricing/) Linux x86 | 태스크 수 × (0.5 vCPU × 0.04856 + 1 GiB × 0.00532) / 60. A·C 120 태스크초, B 180 태스크초 |
| [HTTP API](https://aws.amazon.com/api-gateway/pricing/) | 실제 발송 건수 × 1.29 / 1,000,000 |
| [CloudWatch Logs](https://aws.amazon.com/cloudwatch/pricing/) | 측정 요청의 앱 로그 본문 길이 합계 × 0.67 / 2³⁰. ASCII JSON의 문자 수로 근사 |
| 공통 유지비 | Multi-AZ PostgreSQL 0.051/시간 + 내부 ALB 0.0252/시간 + 엔드포인트 4종 × 2 AZ × 0.013/시간 + (gp3 20GB × 0.276/월 + 비밀 3개 × 0.40/월) / 730시간. 합계를 60으로 나눠 배분 |
| 확정 1,000건당 비용 | 위 합계 / 실제 신규 확정 수 × 1,000 |

예열·학생 가입·이력 검증·실습 환경 생성과 삭제 시간은 계산 범위에서 뺐다. 전송량, ALB LCU, 엔드포인트 처리량, 로그 메타데이터·보관·조회, ECR·S3 보관료와 기타 부대비용도 제외했다. 따라서 공통 유지비를 포함한 **동일 길이 구간 비교용 추정치**다. C에서 미리 연 연결은 HTTP 요청을 보내지 않지만 연결 자체의 비용과 준비 시간은 생긴다.
