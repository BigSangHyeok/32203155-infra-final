# 외부 구성요소

| 구성요소 | 사용 버전 | 라이선스·출처 |
|---|---|---|
| Python / 공식 컨테이너 이미지 | 3.12-slim | Python은 PSF License. 기반 이미지에는 배포판 패키지 라이선스가 각각 적용된다. [Python](https://docs.python.org/3/license.html) · [컨테이너 이미지](https://hub.docker.com/_/python) |
| PostgreSQL | 16, CI 이미지 16-alpine | [PostgreSQL License](https://www.postgresql.org/about/licence/) · [컨테이너 이미지](https://hub.docker.com/_/postgres) |
| Flask | 3.1.3 | [BSD-3-Clause](https://pypi.org/project/Flask/3.1.3/) |
| Gunicorn | 23.0.0 | [MIT](https://pypi.org/project/gunicorn/23.0.0/) |
| psycopg, psycopg-binary, psycopg-pool | 3.2.10, 3.2.10, 3.2.6 | GNU LGPL. 앱은 원본 패키지를 설치해 사용한다. [프로젝트 및 소스](https://www.psycopg.org/) · [풀 패키지](https://pypi.org/project/psycopg-pool/3.2.6/) |
| cachetools | 5.5.2 | [MIT](https://pypi.org/project/cachetools/5.5.2/) |
| Terraform CLI | 1.11.4 | [BUSL-1.1](https://github.com/hashicorp/terraform/blob/v1.11.4/LICENSE) |
| AWS / Random Terraform Provider | 6.25.0 / 3.7.2 | MPL-2.0. [AWS](https://github.com/hashicorp/terraform-provider-aws/blob/v6.25.0/LICENSE) · [Random](https://github.com/hashicorp/terraform-provider-random/blob/v3.7.2/LICENSE) |
| TFLint | 0.55.1 | MPL-2.0 및 일부 BUSL-1.1. [프로젝트 라이선스](https://github.com/terraform-linters/tflint/tree/v0.55.1#license) |

AWS 연결에는 시드니 리전의 공식 [RDS 신뢰 인증서 번들](https://truststore.pki.rds.amazonaws.com/ap-southeast-2/ap-southeast-2-bundle.pem)을 이미지 빌드 시 내려받는다. GitHub Actions의 실행 구성과 액션 버전은 [CI](.github/workflows/ci.yml)와 [수동 CD](.github/workflows/release.yml)에 기록했다.
