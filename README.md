# Delivery_Dashboard

- 운영 DB(AWS RDS MySQL 8.0)를 읽기 전용으로 조회하는 물류·매출 대시보드 (프로토타입)
- 인증: Google 소셜 로그인 + 초대(이메일 접근 규칙) + 권한셋(페이지별 R/C/U/D)
- **권한 관련 작업 전 필독: [PERMISSIONS.md](./PERMISSIONS.md)**
- 배포: 로컬 개발 → GitHub Actions → OCI 서버 Docker Compose
