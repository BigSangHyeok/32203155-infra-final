# 외부 구성요소

| 구성요소 | 사용 버전 | 라이선스·출처 |
|---|---|---|
| Python / 공식 컨테이너 이미지 | 3.12-slim | Python은 PSF License. 기반 이미지에는 배포판 패키지 라이선스가 각각 적용된다. [Python](https://docs.python.org/3/license.html) · [컨테이너 이미지](https://hub.docker.com/_/python) |
| PostgreSQL | 16, CI 이미지 16-alpine | [PostgreSQL License](https://www.postgresql.org/about/licence/) · [컨테이너 이미지](https://hub.docker.com/_/postgres) |
| Playwright Core / @embedded-postgres/windows-x64 | 1.66.0 / 19.0.0-beta.20 | [Playwright, Apache-2.0](https://github.com/microsoft/playwright) · [embedded-postgres, MIT](https://github.com/leinelissen/embedded-postgres). 월 비용 산정용 모바일 화면 확인에만 로컬 PostgreSQL 19와 Chrome 158을 사용했다. |
| Flask | 3.1.3 | [BSD-3-Clause](https://pypi.org/project/Flask/3.1.3/) |
| Werkzeug | 3.1.9 (로컬 검증 환경) | [BSD-3-Clause](https://pypi.org/project/Werkzeug/3.1.9/). Flask 의존성으로 설치하며 앱과 복구 검증에서 암호 해시 함수를 직접 사용한다. |
| Gunicorn | 23.0.0 | [MIT](https://pypi.org/project/gunicorn/23.0.0/) |
| psycopg, psycopg-binary, psycopg-pool | 3.2.10, 3.2.10, 3.2.6 | GNU LGPLv3. 앱은 원본 패키지를 설치해 사용한다. [소스](https://github.com/psycopg/psycopg) · [바이너리](https://pypi.org/project/psycopg-binary/3.2.10/) · [풀 패키지](https://pypi.org/project/psycopg-pool/3.2.6/) |
| cachetools | 5.5.2 | [MIT](https://pypi.org/project/cachetools/5.5.2/) |
| React / React DOM / Scheduler | 19.3.1 / 19.3.1 / 0.28.0 | [MIT](https://github.com/facebook/react/blob/main/LICENSE) |
| @types/react / @types/react-dom / csstype | 19.3.3 / 19.3.0 / 3.2.4 | [DefinitelyTyped, MIT](https://github.com/DefinitelyTyped/DefinitelyTyped) · [csstype, MIT](https://github.com/frenic/csstype) |
| TypeScript / Vite | 5.9.3 / 8.4.2 | [Apache-2.0](https://github.com/microsoft/TypeScript/blob/main/LICENSE.txt) · [MIT](https://github.com/vitejs/vite/blob/main/LICENSE) |
| Lucide React | 1.90.0 | [ISC 및 MIT](https://github.com/lucide-icons/lucide/blob/main/LICENSE) |
| Pretendard Variable | 1.3.9 | [SIL OFL 1.1](https://github.com/orioncactus/pretendard) |
| Terraform CLI | 1.11.4 | [BUSL-1.1](https://github.com/hashicorp/terraform/blob/v1.11.4/LICENSE) |
| AWS / Random Terraform Provider | 6.25.0 / 3.7.2 | MPL-2.0. [AWS](https://github.com/hashicorp/terraform-provider-aws/blob/v6.25.0/LICENSE) · [Random](https://github.com/hashicorp/terraform-provider-random/blob/v3.7.2/LICENSE) |
| TFLint | 0.55.1 | MPL-2.0 및 일부 BUSL-1.1. [프로젝트 라이선스](https://github.com/terraform-linters/tflint/tree/v0.55.1#license) |
| Boto3 / Botocore | 1.44.23 / 1.44.23 (로컬 실험 환경) | Apache-2.0. [Boto3](https://github.com/boto/boto3) · [Botocore](https://github.com/boto/botocore). S1 장애 주입과 복원 시점 기록에 사용한다. |
| AWS CLI / crane | v2 / 0.22.1 | Apache-2.0. [AWS CLI](https://github.com/aws/aws-cli/tree/v2) · [crane](https://github.com/google/go-containerregistry/tree/v0.22.1/cmd/crane) |
| Gitleaks | 8.30.1 | [MIT](https://github.com/gitleaks/gitleaks/blob/v8.30.1/LICENSE) · [도구 및 체크섬](https://github.com/gitleaks/gitleaks/releases/tag/v8.30.1) |

AWS 연결에는 시드니 리전의 공식 [RDS 신뢰 인증서 번들](https://truststore.pki.rds.amazonaws.com/ap-southeast-2/ap-southeast-2-bundle.pem)을 이미지 빌드 시 내려받는다. GitHub Actions의 실행 구성과 액션 버전은 [CI](.github/workflows/ci.yml)와 [수동 CD](.github/workflows/release.yml)에 기록했다.

| GitHub Actions에서 사용한 액션 | 라이선스와 원문 |
|---|---|
| 저장소 준비·Python 설치·검사 결과 보관 | MIT · [checkout v4](https://github.com/actions/checkout/blob/v4/LICENSE) · [setup-python v5](https://github.com/actions/setup-python/blob/v5/LICENSE) · [upload-artifact v4](https://github.com/actions/upload-artifact/blob/v4/LICENSE) |
| Terraform·TFLint 설치 | [setup-terraform v3, MPL-2.0](https://github.com/hashicorp/setup-terraform/blob/v3/LICENSE) · [setup-tflint v4, MIT](https://github.com/terraform-linters/setup-tflint/blob/v4/LICENSE) |
| 수동 배포용 임시 인증 | [configure-aws-credentials v4, MIT](https://github.com/aws-actions/configure-aws-credentials/blob/v4/LICENSE) |

직접 사용한 패키지는 [Python 요구사항](app/requirements.txt), [프론트엔드 잠금 파일](app/package-lock.json), [Terraform 잠금 파일](terraform/.terraform.lock.hcl)과 대조했다. 로컬 검증 버전은 관측값이며 모든 컨테이너의 간접 의존성 버전을 고정하지는 않는다. 배포 도구의 실행 파일과 설치된 패키지 폴더는 제출본에서 제외한다.

프론트엔드는 [Node.js 24](https://hub.docker.com/_/node)로 빌드한다. 배포 파일에는 React, React DOM, Scheduler, Lucide, Pretendard의 [라이선스 고지](app/public/licenses.txt)를 포함했다.

행사 카드는 예시 사진을 사용한다. [Unsplash 라이선스](https://unsplash.com/license) · [축제](https://images.unsplash.com/photo-1516450360452-9312f5e86fc7) · [영화](https://images.unsplash.com/photo-1585647347384-2593bc35786b) · [코딩](https://images.unsplash.com/photo-1517694712202-14dd9538aa97) · [도예](https://images.unsplash.com/photo-1610701596007-11502861dcfa) · [육상](https://images.unsplash.com/photo-1461896836934-ffe607ba8211) · [전시](https://images.unsplash.com/photo-1518998053901-5348d3961a04) · [기타](https://images.unsplash.com/photo-1471478331149-c72f17e33c73) · [강연](https://images.unsplash.com/photo-1540575467063-178a50c2df87) · [캠퍼스](https://images.unsplash.com/photo-1523240795612-9a054b0db644)

화면 기획 시 추천 행사와 주제 탐색, 검색, 신청 내역 배치를 참고했다. [Luma](https://luma.com/discover) · [Eventbrite](https://www.eventbrite.com/d/south-korea--seoul/events/) · [온오프믹스](https://www.onoffmix.com/)
