# 단국티켓 월 운영비 산정 근거

**시드니에서 웹 2개를 한 달 유지하고 3,000명이 이용하면 월 183.04 USD, 월간 활성 사용자 1명당 0.0610 USD로 추정한다.** 기준일은 2026-12-12다. 실습 때 낸 금액과 구분하기 위해 온디맨드 첫 구간 단가를 적용하고 무료 한도·크레딧·약정 할인·세금은 제외했다. 학생 수와 이용 빈도는 가정이다.

![월간 고정비와 사용량 비용](monthly.svg)

## 학생이 이용하는 과정

같은 영화 상영회를 검색한 뒤 더미 학생으로 가입해 예약했다. 잔여석이 30석에서 29석으로 바뀌고, 새로고침한 뒤에도 본인 내역에 한 건만 남았다. [기존 AWS 첫 화면](../measurements/aws-desktop.png)과 아래 로컬 검증은 서로 다른 실행이다.

| ① 참여 대상·일정·좌석 | ② 예약 확정 | ③ 새로고침 후 내 예약 |
|---|---|---|
| ![예약 전 30석](detail.png) | ![예약 후 잔여 29석](confirmation.png) | ![예약 이력 한 건](history.png) |

## 입력을 정한 방법

| 구분 | 근거와 사용 방식 |
|---|---|
| 인프라 | [서비스](../../terraform/service.tf), [망](../../terraform/network.tf), [DB](../../terraform/data.tf), [ALB](../../terraform/ingress.tf)를 기준으로 한 달 730시간을 가정했다. 기본 서비스만 계산하며 실험용 복원 DB와 S1 성능 로그는 제외했다. |
| 참여 규모 | 월간 활성 사용자(MAU)는 한 달에 한 번 이상 이용한 중복 제거 학생 수다. 월 공지 도달 인원 2,000·6,000·20,000명 중 절반이 이용한다고 가정했다. 실제 재학생 통계나 유입 조사 결과는 없다. 행사 하나의 첫 1분에 신청하는 600명은 별도 피크 가정이다. |
| 방문 빈도 | 1명이 주 1회씩 월 4회 방문한다고 가정했다. 방문당 API 8건은 첫 화면의 본인 확인·목록 2건과 검색·상세·잔여석·신청·예약 내역 등 추가 6건을 합친 평균이다. 신청 8건이라는 뜻은 아니다. |
| 실측한 API 본문 | [S2 비교표](../s2/comparison.csv)의 A1~A3에서 회차별 응답 바이트와 앱 로그 바이트를 각각 3,000건으로 나눈 뒤 중앙값을 구했다. 요청당 응답 886바이트, 로그 본문 155.478바이트다. 화면 요청에도 같은 로그 크기를 근삿값으로 사용했다. |
| 로컬 화면 | [배포 이미지](../s2/deployment.json)의 커밋 `95001ca`에서 빌드한 정적 파일을 Flask와 임시 PostgreSQL 19에서 제공했다. AWS 실험 DB는 PostgreSQL 16이다. [파일 크기](bundle.json)와 [Chrome 측정값](browser.json)을 분리했다. |

### 화면 요청의 중복 계산 방지

Chrome 158의 새 브라우저 컨텍스트(390×844)에서 첫 화면의 로딩이 끝나면 같은 주소를 다시 열었다. 두 번 모두 Resource Timing과 Navigation Timing에서 전송이 발생한 요청을 세었다. 캐시를 사용하면 본문 전송량을 0으로 보며, 재검증 응답은 요청 수에 포함했다. 각 방문의 API 2건은 위의 8건에 이미 포함되어 아래 표에서 제외했다.

| 화면 | 정적 요청 | 본문 바이트 | 세부 구성 |
|---|---:|---:|---|
| 첫 방문 | 22 | 1,685,225 | HTML·JS·CSS 각 1, 폰트 10, 사진 8, 브라우저의 favicon 요청 1(404 응답 207바이트 포함) |
| 재방문 | 9 | 437 | HTML 1, 사진 재검증 8(304). JS·CSS·폰트는 캐시 사용 |

월 1인당 **81건** = API 8 × 4 + 정적 요청 22 + 9 × 3. 따라서 3,000명이 243,000건을 보낸다. 응답 헤더는 요청당 512바이트로 가정했다. 월 외부 전송은 `3,000 × (1,685,225 + 437 × 3 + 886 × 32 + 512 × 81) ÷ 2³⁰ = 4.9072 GB`다. 화면 측정은 모바일 예시 한 건이며 브라우저, 캐시 상태, 이미지 수에 따라 달라진다.

## 월 비용 계산

[AWS 공개 가격표 읽는 법](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/using-the-aws-price-list-bulk-api-fetching-price-list-files-manually.html)을 따라 시드니 단가의 서비스 코드, SKU, 사용 단위, 가격표 버전, 원본 URL을 [기존 9개](../s2/rates.json)와 [추가 11개](extra-rates.json)에 보관했다. 모든 값은 USD이고 표시는 반올림했다.

| 기본 구성의 고정비 | 산식 | 월 USD |
|---|---|---:|
| [인터페이스 엔드포인트](https://aws.amazon.com/privatelink/pricing/) | ECR API·ECR Docker·Logs·Secrets Manager 4종 × 2 AZ × 730시간 × 0.013. S3는 게이트웨이 방식 | 75.9200 |
| [Fargate Linux x86](https://aws.amazon.com/fargate/pricing/) | 2개 × 730시간 × (0.5 vCPU × 0.04856 + 1 GiB × 0.00532) | 43.2160 |
| [RDS PostgreSQL](https://aws.amazon.com/rds/postgresql/pricing/) | db.t4g.micro Multi-AZ 730시간 × 0.051 + gp3 20GB × 0.276. 대기 DB 포함 단가를 한 번 적용 | 42.7500 |
| [내부 ALB](https://aws.amazon.com/elasticloadbalancing/pricing/) | 1개 × 730시간 × 0.0252 | 18.3960 |
| [시크릿](https://aws.amazon.com/secrets-manager/pricing/)·[경보](https://aws.amazon.com/cloudwatch/pricing/) | 관리자·예약·담당자 3개 × 0.40 + 정상 대상 수와 확장용 경보를 표준 지표 3개로 가정 × 0.10 | 1.5000 |
| [ECR](https://aws.amazon.com/ecr/pricing/)·[S3](https://aws.amazon.com/s3/pricing/) | 이미지 한 버전의 레이어 합 58,410,063바이트 ÷ 2³⁰ × 0.10 + 상태·버전 등 0.1GB 가정 × 0.025 | 0.0079 |
| **고정비 합계** | 사용량과 무관하게 한 달 내내 유지하는 구성 | **181.7899** |

| 3,000명 기준 사용량 비용 | 산식과 가정 | 월 USD |
|---|---|---:|
| [HTTP API](https://aws.amazon.com/api-gateway/pricing/) | 요청 243,000건 × 1.29 / 100만 건. 작은 요청 1건을 과금 1회로 계산 | 0.3135 |
| [외부 전송](https://aws.amazon.com/ec2/pricing/on-demand/) | 4.9072GB × 0.114. 월 무료 전송량을 다른 곳에서 모두 썼다고 가정 | 0.5594 |
| ALB 용량 | 약 5.139 LCU 시간 × 0.008. 응답량에 요청당 1KiB를 더했다. 균일한 부하에서 요청마다 새 연결 1개·유지 10초·기본 규칙만 가정하면 처리량 차원이 가장 크다. 실제 과금은 시간별 최대 차원에 따라 달라진다. | 0.0411 |
| CloudWatch Logs | 0.4327GB × 0.67 + 7일 보관분 × 0.033/GB·월. 요청당 로그에 26바이트를 더하고 상태 확인은 건당 200바이트로 가정 | 0.2932 |
| 엔드포인트 처리·[AZ 간 DB 전송](https://aws.amazon.com/rds/pricing/) | 로그량 + 기타 0.01GB에 GB당 0.01. API와 상태 확인이 각각 DB와 4KiB를 교환하며 절반이 AZ를 넘는다고 가정해 앱 측 4.1931GB × 0.01 추가 | 0.0464 |
| 기타 호출 | 시크릿 100건 × 0.000005 + S3 쓰기 100건 × 0.0000055 + 읽기 1,000건 × 0.00000044 | 0.0015 |
| **사용량 합계** | 호출·전송·로그 사용량에 따른 비용 | **1.2550** |

[ALB 상태 확인](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/target-group-health-checks.html)은 노드 2개 × 태스크 2개 × 730 × 3,600 ÷ 5초 = 2,102,400건으로 추정했다. `/ready`는 DB를 확인하고 앱 로그를 남긴다. 이 요청은 API Gateway를 거치지 않는다.

**월 합계**는 반올림 전 고정비와 사용량 비용을 더한 183.04496858 USD다. 이를 3,000명으로 나누면 월 1명당 0.06101499 USD다. 외부 전송 무료 한도가 4.91GB 이상 남았다면 같은 모델은 월 182.49 USD가 된다. 서비스별 무료 제공량, 초과 백업 저장소·DB CPU 크레딧, 일회성 배포·복원과 롤링 배포 중 추가 태스크, 로그 조회 등은 개별 청구 조건을 검증하지 않아 제외했다. 학교 인증 연동과 운영 인건비도 별도다.

## 다시 계산하기

Python 3.12 표준 라이브러리만 사용한다. [계산 코드](../../scripts/monthly_cost.py)는 네트워크에 연결하지 않는다. [월별 항목표](monthly.csv)의 열은 네 가지 운영 가정이며 [S2의 60초 추정액](../s2/README.md)을 월간으로 배수 환산하지 않았다.

```sh
python scripts/monthly_cost.py --check
python tests/test_monthly_cost.py -v
python scripts/monthly_cost.py --mau 3000 --tasks 3
python scripts/monthly_cost.py --mau 3000 --tasks 2 --free-egress-gb 100
```

가정을 바꾼 뒤에는 `--write`로 표와 차트를 다시 만든다. CI는 `--check`로 공개된 CSV·SVG와 다시 계산한 값을 대조한다. 가격표는 고정되어 있어 실제 도입 시점에는 각 SKU의 최신 단가와 사용 구간을 다시 확인해야 한다.
