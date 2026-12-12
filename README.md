# 단국대학교 캠퍼스 행사 예약

## 소개

단국대학교 학생들은 참여할 행사를 찾으려면 학과 단체 채팅방과 학과 홈페이지 등 여러 채널의 공지를 일일이 확인해야 한다. 이 프로젝트는 학과·단과대·학교 행사를 한 목록에 모아, 학생이 참여 대상과 일정을 비교하고 원하는 행사를 바로 예약할 수 있도록 기획한 웹 서비스다.

인기 행사 접수 시작 직후에도 학생들이 빠르게 조회하고 신청할 수 있도록 **성능·확장**을 1순위로, 서버 일부에 장애가 생겨도 접수를 이어갈 수 있도록 **가용성**을 2순위로 둔다. [서비스 요구사항과 부하 산정 근거](docs/REPORT.md)

## 예약 화면

**단국티켓**에서 행사명·주최 단위·날짜로 행사를 찾고, 상세 화면에서 참여 대상과 잔여 좌석을 확인한다. 학생 가입이나 로그인 후 예약하면 ‘내 예약’에서 확인할 수 있다. 아래는 새 실습 DB의 예시 행사 8건으로 확인한 React·TypeScript 화면이다.

![단국티켓 행사 탐색 화면](evidence/build/ui-desktop.png)

[모바일 화면](evidence/build/ui-mobile.png) · [모바일 예약 확인](evidence/build/ui-confirmed.png)

앱 컨테이너를 빌드하면 Node.js 24에서 Vite를 실행하고 Flask가 완성된 화면과 API를 함께 제공한다. 개발 중에는 로컬 Flask API를 8080 포트에서 실행한 뒤 `app` 폴더에서 `npm ci`와 `npm run dev`를 실행한다. 기존 DB에는 `app/migrate.py`를 적용해 장소 필드를 추가한다.

## 인프라 설계

AWS 시드니 리전의 두 가용 영역에서 ECS Fargate 앱이 요청을 나눠 받는다. 공개 행사 설명은 앱에서 캐시하고, 선착순 예약과 잔여석은 RDS PostgreSQL에서 함께 갱신한다. [전체 구성도와 요청·배포 흐름](docs/REPORT.md#인프라-설계)

## 구축과 검증

시드니에서 Terraform으로 배포한 뒤 서비스 자원 60건을 삭제하고 빈 상태에서 재생성했다. 두 배포 모두 실제 HTTPS에서 학생 가입·예약·내역 조회에 성공했고, 두 AZ의 웹 태스크가 정상 응답했다. push 시 Terraform 형식·유효성, TFLint, plan 정책, PostgreSQL 예약 동작을 검사한다. [두 배포의 실행 기록과 화면](evidence/build/aws-live.md) · [재현 방법](docs/DEPLOY.md) · [push 검사](https://github.com/BigSangHyeok/32203155-infra-final/actions/workflows/ci.yml)
