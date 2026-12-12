# 단국대학교 캠퍼스 행사 예약

[최종 보고서 PDF](docs/REPORT.pdf) · [Markdown 원고](docs/REPORT.md) · [실험 증빙](evidence/README.md) · [AI 활용 기록](ai-log.md)

## 소개

단국대학교 학생들은 참여할 행사를 찾으려면 학과 단체 채팅방과 학과 홈페이지 등 여러 채널의 공지를 일일이 확인해야 한다. 이 프로젝트는 학과·단과대·학교 행사를 한 목록에 모아, 학생이 참여 대상과 일정을 비교하고 원하는 행사를 바로 예약할 수 있도록 기획한 웹 서비스다.

인기 행사 접수 시작 직후에도 학생들이 빠르게 조회하고 신청할 수 있도록 **성능·확장**을 1순위로, 서버 일부에 장애가 생겨도 접수를 이어갈 수 있도록 **가용성**을 2순위로 둔다. [서비스 요구사항과 부하 산정 근거](docs/REPORT.md)

## 예약 화면

**단국티켓**에서 행사명·주최 단위·날짜로 행사를 찾고, 상세 화면에서 참여 대상과 잔여 좌석을 확인한다. 학생 가입이나 로그인 후 예약하면 ‘내 예약’에서 확정 내역을 볼 수 있다. 예시 행사 8건의 일정은 실습 DB를 생성한 날을 기준으로 정해져 화면마다 날짜가 다를 수 있다.

![단국티켓 행사 탐색 화면](evidence/build/ui-desktop.png)

**데스크톱 예약 과정** — 로컬에서 학생 계정으로 캠퍼스 영화 상영회를 예약했다. 잔여 좌석이 30석에서 29석으로 줄었고, 새로고침 후에도 ‘내 예약’에 확정 내역 한 건이 남았다.

| 행사 상세 | 예약 확정 | 내 예약 |
|:---:|:---:|:---:|
| [![캠퍼스 영화 상영회 상세 정보와 잔여 좌석 30석](evidence/build/ui-desktop-detail.png)](evidence/build/ui-desktop-detail.png) | [![예약 확정 메시지와 잔여 좌석 29석](evidence/build/ui-desktop-confirmed.png)](evidence/build/ui-desktop-confirmed.png) | [![새로고침 후 내 예약에 표시된 영화 상영회 한 건](evidence/build/ui-desktop-history.png)](evidence/build/ui-desktop-history.png) |

[모바일 행사 목록](evidence/build/ui-mobile.png) · [모바일 예약 확인](evidence/build/ui-mobile-confirmed.png)

앱 컨테이너를 만들 때 Node.js 24에서 Vite로 React·TypeScript 화면을 빌드한다. Flask가 완성된 화면과 API를 함께 제공한다. 개발 중에는 로컬 Flask API를 8080 포트에서 실행한 뒤 `app` 폴더에서 `npm ci`와 `npm run dev`를 실행한다. 기존 DB에는 `app/migrate.py`를 적용해 장소 필드를 추가한다.

## 인프라 설계

AWS 시드니의 두 가용 영역에 ECS Fargate 앱을 배치한다. API Gateway와 내부 ALB를 통해 요청을 분산하고, 공개 행사 정보는 태스크별로 30초간 캐시한다. 예약은 RDS PostgreSQL에서 행사 행을 잠그고 확정한다. [초기 계획과 구현 비교](docs/REPORT.md#초기-계획과-구현의-차이)

![단국티켓의 요청 경로와 두 가용 영역의 웹·DB 구성](docs/diagrams/service.png)

[draw.io 원본(XML)](docs/architecture.xml) · [조회와 예약](docs/diagrams/reservation.png) · [배포와 재생성](docs/diagrams/release.png)

## 구축과 검증

**AWS 자격 증명 없이 확인하기** — 제출본을 새 폴더에 풀고 저장소 루트에서 실행한다. 검산은 Python 3.12만 있으면 된다.

```sh
python tests/test_architecture.py
python scripts/verify_experiments.py
python scripts/monthly_cost.py --check
```

Ubuntu에서 Terraform 1.11.4와 TFLint 0.55.1로 `bash scripts/check-infra.sh`를 실행하면 7개 plan을 검사한다. Docker가 있으면 `bash scripts/check-service.sh`로 임시 PostgreSQL 16과 앱을 띄워 예약을 시험한다. [준비물과 명령](docs/DEPLOY.md#1-aws-자격-증명-없이-다시-검사하기) · [구성도와 배포 이력 대조](evidence/build/reproduction.md)

시드니에서 서비스 자원 60건을 삭제한 뒤 빈 상태에서 재생성했다. 두 배포 모두 HTTPS에서 학생 가입·예약·내역 조회에 성공했고, 두 AZ의 웹 태스크가 정상 응답했다. [두 배포의 실행 기록과 화면](evidence/build/aws-live.md) · [재현 방법](docs/DEPLOY.md) · [push 검사](https://github.com/BigSangHyeok/32203155-infra-final/actions/workflows/ci.yml)

[보안·DevSecOps 점검](evidence/security/README.md)에서 접근 경로와 역할별 권한, TFLint·plan 검사, 시크릿 스캔과 [라이선스](THIRD_PARTY.md)를 확인할 수 있다. [공개 저장소](https://github.com/BigSangHyeok/32203155-infra-final)

## 기본 성능

[목표별 달성 여부](docs/REPORT.md#sli와-slo-종합-판정) · [실험 증빙과 검산 방법](evidence/README.md) · [21회 측정표](evidence/sli.csv) · [AI 제안의 오류와 수정 근거](evidence/ai-verification.md)

새 React 화면을 시드니에 재배포하고 정상 상태에서 7회 측정했다. **피크 3회 모두 60초 동안 보낸 3,000건이 성공했다.** 회차마다 2,990건은 60초 안에, 10건은 직후에 완료됐다. 피크 중 가장 느린 회차의 p95는 조회 211ms, 예약 224ms였다.

이어서 [S2 성장 실험](scenarios/S2.md)에서 웹 태스크를 2개에서 3개로 늘렸다. 예약 p95 중앙값은 1.3ms 줄고 추정 비용은 5.9% 늘어 다음 배포의 기본값은 2개로 유지한다. [성능·비용 비교 그래프](evidence/s2/comparison.svg) · [검산 화면](evidence/s2/verification.png)

[S1 장애 실험](scenarios/S1.md)에서 웹 태스크 하나를 네 차례 중단했다. 기존 서버가 조회와 예약을 처리한 시간은 대상 이탈 후 0.558~2.452초였다. 예약 720건의 유실과 중복은 없었고, 상세 조회 1건에서 502가 발생했다. [복구 시간 비교](evidence/s1/timeline.svg) · [측정 자료와 검산](evidence/s1/README.md)

[백업·복구 실험](evidence/recovery/README.md)에서 RDS를 별도 DB로 시점 복원했다. **관측 RPO 7분 12.791초, RTO 19분 51.797초**로 각각 목표 10분과 60분을 충족했다. 원본 48건 중 복원 시점까지의 5건이 모두 보존됐고 이후 확정된 43건은 복원본에 없었다. 기존 예약 확인과 신규 신청·재시도까지 격리된 앱에서 검증했다.

[AWS 화면과 측정 결과](evidence/measurements/README.md) · [실험 방법](docs/EXPERIMENTS.md) · [복구 검산 화면](evidence/recovery/verification.png)

## 비용과 상용화

각 학과가 공지 링크를 공유하고, 학생은 한곳에서 참여 조건과 잔여석을 확인한 뒤 신청 내역을 다시 볼 수 있다. [예약 전·후와 내역 화면](evidence/cost/README.md#학생이-이용하는-과정)

시드니에서 웹 2개를 월 730시간 운영하고 3,000명이 이용한다고 가정하면 **월 183.04 USD, 1명당 0.0610 USD**다. 무료 한도·크레딧·세금 적용 전 추정치다. `python scripts/monthly_cost.py --check`로 검산할 수 있다. [도입 판단과 성장 위험](docs/REPORT.md#창의상용화-검토) · [비용 산정 근거](evidence/cost/README.md)
