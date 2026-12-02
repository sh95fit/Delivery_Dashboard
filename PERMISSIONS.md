# 권한(P11) 작업 규칙 — 새 기능·API·화면을 만들기 전에 반드시 읽을 것

> 이 문서는 권한셋 구조(P11, 2026-12 완료)의 **불변 규칙**과 **작업 체크리스트**입니다.
> AI 도우미에게 작업을 맡길 때도 이 파일을 먼저 읽히세요.
> 기준 커밋: `f22c011` (P11 Step3-13b fix)

---

## 0. 한 줄 요약

**새 API를 만들면 `backend/app/permissions.py`의 `RULES`에 규칙 한 줄을 추가하고, 화면 버튼은 그 규칙과 같은 `useCan(페이지키, 연산)`으로 감싼다. 테스트로 확인한다.**
규칙이 없는 API는 **배포해도 403**이 납니다 (기본 차단).

---

## 1. 구조 (어디서 무엇을 판정하나)

| 층 | 파일 | 역할 |
|---|---|---|
| 페이지 목록 | `backend/app/permissions.py` → `PAGE_KEYS` | 권한셋에 들어갈 수 있는 화면키의 유일한 목록 |
| 경로 → 권한 | `backend/app/permissions.py` → `RULES`, `resolve()` | (메서드, 경로) → (페이지키, R/C/U/D). **위에서부터 첫 번째로 맞는 규칙이 이김** |
| 판정 | `backend/app/permissions.py` → `allowed()` | 마스터 → 전부 허용 / 권한셋 grants 확인 / 없으면 차단 |
| 1차 방어 | `PermissionMiddleware` | 모든 요청에 적용. 규칙 없는 경로 = 403 "권한 설정이 없는 경로입니다" |
| 2차 방어 | `backend/app/deps.py` → `require_admin` | 라우터 쓰기 API에 붙임. 미들웨어와 **같은** `resolve`/`allowed` 사용 |
| 마스터 전용 | `backend/app/deps.py` → `require_super` | `/users`, `/permission-sets` (grants와 무관) |
| 권한 데이터 | `backend/app/services/permission_service.py` | `is_super`, `perm_of`(이메일 접근 규칙 → grants), **60초 캐시**, `invalidate()` |
| 화면 판정 | `frontend/src/layouts/perm.ts` → `useCan(page, op)` | `/me`의 `is_super`·`grants` 기준 |
| 메뉴 | `frontend/src/layouts/nav.ts` | `page` = R 권한 있어야 표시, `superOnly` = 마스터 전용 |

판정 흐름: 로그인(세션) → `resolve(경로, 메서드)` → `allowed(이메일, 페이지, 연산)`
- 마스터 = `accounts.is_super` (비상용으로 `ADMIN_EMAILS` 환경변수)
- 일반 사용자 = 활성 계정 + 초대 수락(`activated_at`) + **이메일** 접근 규칙(`auth_access_rules.kind='email'`) → 권한셋 grants

---

## 2. 절대 규칙 (어기면 버그·보안 사고)

1. **새 API = `RULES`에 규칙 한 줄이 필수입니다.** 없으면 기본 차단(403)입니다. 규칙의 위치(순서)도 중요합니다. 넓은 규칙(`^/workers`)보다 **좁은 규칙(`^/workers/import`)을 위에** 둡니다.
2. **서버와 화면의 연산은 같아야 합니다.** 화면 버튼의 `useCan(page, op)`는 그 버튼이 부르는 API의 `resolve()` 결과와 정확히 같아야 합니다. 다르면 "버튼은 보이는데 403" 또는 "권한은 있는데 버튼이 없음"이 생깁니다.
3. **쓰기 API에는 `Depends(require_admin)`을 붙입니다.** 이름과 달리 "관리자 전용"이 아니라 "권한셋 판정"입니다(2중 방어). `is_admin_email` 같은 개별 판정 함수를 새로 만들지 마세요. 이미 제거했습니다.
4. **화면에서 `is_admin`·`isAdmin`을 쓰지 않습니다.** `/me`에는 `is_admin`이 없습니다. 항상 `useCan`을 씁니다. 하위 컴포넌트 prop 이름은 `canEdit`/`canAdd`/`canDel`을 씁니다.
5. **R이 꺼지면 C/U/D도 강제로 꺼집니다** (`permission_admin_service.normalize_grants`). 화면에서 C/U/D만 있고 R이 없는 경우는 생기지 않습니다.
6. **권한 변경은 최대 60초 늦게 반영됩니다** (프로세스 메모리 캐시). 권한·계정을 바꾸는 서비스 코드는 반드시 `permission_service.invalidate(email)` 또는 `invalidate()`를 호출합니다.
7. **접근 규칙은 이메일 전용입니다.** 도메인 규칙은 폐지됐습니다(마이그레이션 043·044, DB 제약 `ck_auth_access_rules_email_only`). 도메인 기반 로직을 다시 만들지 마세요.
8. **페이지키(`PAGE_KEYS`)를 바꿀 때는 네 곳을 함께 고칩니다:** `PAGE_KEYS`, `nav.ts`의 `page`, 기존 권한셋 grants를 옮기는 마이그레이션(040·041 방식 참고), 테스트. grants에 모르는 키가 있으면 저장할 때 400이 납니다.
9. **내부 토큰(`X-Internal-Token`)은 `internal@lunchlab.me`로 인식되고, 지금은 전부 403입니다.** 서버 간 호출용으로 쓰려면 별도로 설계하세요. 임시 테스트는 `ADMIN_EMAILS`에 잠깐 추가했다가 빼는 방식으로만 합니다.

---

## 3. 연산 기준 (기본값과 예외)

**기본값:** `GET=R`, `POST=C`, `PUT/PATCH=U`, `DELETE=D` (`RULES`의 op가 `None`일 때 메서드로 자동 결정)

**예외 (의도적으로 기본값과 다르게 둔 규칙 — 바꾸지 말 것)**

| 경로 | 메서드 | 연산 | 이유 |
|---|---|---|---|
| `/worklogs/export` | GET | R | 근무표 다운로드 = 열람 |
| `/worklogs/(close\|reopen)` | POST | U | 마감 = 편집 행위 |
| `/incentive/...` 쓰기 전체 | POST/PUT/DELETE | **U** | 정산 편집은 U 하나로 판정 (조정 삭제가 POST인 등 메서드가 CRUD와 맞지 않음). 화면도 `useCan("incentive","U")` 하나 |
| `/logistics/export` | GET | C | 물류비 엑셀 = 관리자 계열 |
| `/fuel/export` | GET | R | 유류비 엑셀 = 열람 |
| `/fuel/...` | 전체 | 페이지 `vehicles` | 유류비는 차량 권한으로 통합 |
| `/workers/import` | 전체 | C | 일괄 등록 |
| `/workers/{id}/(accounts\|vehicles)/check` | POST | **R** | 저장 전 미리보기(저장 안 함). U만 있는 사용자가 이력을 수정할 때 막히지 않게 |
| `/internal-targets/search` | GET | C | 대상 추가용 검색 |
| `/routes/{날짜}/{매니저}/refresh` | POST | C | 경로 강제 갱신 (페이지 `dashboard`) |
| `/routes/...preview` | POST | R | 미리보기 |
| `/me`, `GET /managers`, `GET /vehicles` | GET | 공용 | 권한셋이 있는 로그인 사용자면 허용 |
| `/users`, `/permission-sets` | 전체 | 공용 → `require_super` | 미들웨어는 로그인만 확인하고, 실제 권한은 마스터 전용 |

예외를 새로 만들면 **이 표에 한 줄 추가**하고, 그 이유를 `RULES` 주석에도 적습니다.

---

## 4. 새 기능 체크리스트 (복사해서 PR·커밋 설명에 붙이기)

```
[ ] 1. 새 API의 (메서드, 경로) → (페이지키, 연산)을 정했다 (3장 기본값 또는 예외)
[ ] 2. permissions.py RULES에 규칙을 추가했다 — 더 넓은 규칙보다 위에
[ ] 3. 쓰기 라우터에 Depends(require_admin), 조회는 Depends(get_current_email)
[ ] 4. 화면 버튼·폼을 같은 useCan(페이지키, 연산)으로 감쌌다
       - 추가 버튼·추가 폼 = C / 수정 버튼·수정 폼 = U / 삭제 버튼 = D
       - 표 '관리' 칸 머리와 각 행의 조건이 같다 (예: canEdit || canDel)
       - 폼 하나로 추가·수정을 함께 하면: open={mode==="add" ? canAdd : canEdit}
[ ] 5. backend/tests/test_permissions.py에 resolve 테스트를 추가했다
[ ] 6. 권한·계정을 바꾸는 코드면 permission_service.invalidate() 호출
[ ] 7. 새 화면이면 PAGE_KEYS·nav.ts·grants 마이그레이션·테스트 (2장 8번)
[ ] 8. 배포 후 '테스트 권한셋'(R+U만 / R+C+D만)으로 실제 클릭 확인 (6장)
```

---

## 5. 자주 쓰는 확인 명령 (레포 최상단에서 실행)

```bash
# 경로가 어떤 권한으로 판정되는지 (백엔드 컨테이너 또는 venv에서)
python -c "from app.permissions import resolve; print(resolve('/workers/3/rates', 'POST'))"

# 화면에서 is_admin을 다시 쓰는 곳이 없는지 (출력이 없어야 정상)
grep -rn -w -E "is_admin|isAdmin|is_admin_email" backend/app frontend/src

# 화면 권한 판정 위치 한눈에 보기
grep -rn "useCan(" frontend/src

# 개별 관리자 판정을 다시 만든 곳이 없는지 (출력이 없어야 정상)
grep -rn "is_super(" backend/app/routers
```

> 주의: 이 서버에서는 `git grep`이 결과를 못 찾는 경우가 있었습니다. 확인할 때는 일반 `grep`을 쓰세요.

---

## 6. 배포 후 회귀 점검 방법

1. 마스터 계정 → 설정 → 권한 → 권한셋에서 **"테스트-U만"**(모든 화면 R+U)을 만듭니다.
2. 테스트 이메일에 이 권한셋을 지정하고, **1분 기다린 뒤**(캐시) 로그인합니다.
3. 추가·삭제 버튼은 안 보이고 '수정'만 보이는지, 저장할 때 403이 나지 않는지 확인합니다.
4. 같은 권한셋을 R+C+D로 바꿔서 반대로 보이는지 확인합니다. 인센티브는 U가 없으니 편집이 전부 막혀야 정상입니다.
5. "뷰어(전체영역)" 계정은 쓰기 버튼이 하나도 없어야 합니다.
6. 끝나면 테스트 사용자를 원래 권한셋으로 되돌리거나 비활성화합니다. 그 다음 테스트 권한셋을 삭제합니다(사용 중인 권한셋은 삭제가 막힘).

문제가 생기면 남길 것: 화면, 누른 버튼, 메시지, F12 → Network에서 빨간 요청의 주소와 상태 코드.

---

## 7. 초대·계정 흐름 (건드릴 때 주의)

- 초대: 마스터가 이메일 + 권한셋 + 유효기간(1~30일)으로 초대합니다. 그러면 이메일 규칙 upsert + 새 초대가 한 트랜잭션으로 처리되고, 메일이 자동 발송됩니다(`user_service`).
- 발송 제한: 같은 이메일에 1분 1회, 1시간 5회. 이력은 `auth_invite_sends`(045)에 쌓이고, `pg_advisory_xact_lock`으로 직렬화합니다.
- 수락: 첫 구글 로그인 때 `account_service.accept_on_login`이 처리합니다. **소프트 삭제된 계정은 같은 행을 되살립니다**(`accounts.email` UNIQUE 충돌 방지).
- 로그인 거부 사유: `login_block_reason()` → `inactive` / `expired` / `not_invited` → `LoginPage.tsx`에 메시지로 표시.
- 삭제는 비활성 상태인 일반 사용자만 가능합니다(소프트 삭제). 마스터와 본인은 비활성화·삭제할 수 없습니다.
- "초대 수락 + 계정 없음" 행은 목록에서 숨깁니다(`user_status` → `none`). 다시 쓰려면 '사용자 추가'로 초대합니다.
- 이메일 비교는 항상 `lower()`로 합니다.

---

## 8. 작업 원칙 (AI 도우미·작업자 공통)

- 코드를 확인하지 않고 수정 가이드를 만들지 않습니다. 함수·테이블·컬럼·경로는 실제 레포에서 확인한 것만 씁니다.
- 심볼을 지우거나 바꾸기 전에 레포 전체에서 사용처를 검색합니다(테스트 포함).
- 수정 가이드는 **줄 번호가 아니라 내용 기준**(찾을 단어 → 바꾸기 전/후)으로 씁니다. 줄 번호는 앞선 수정 때문에 밀립니다.
- 검증 명령에는 "바뀐 줄"뿐 아니라 **"남아 있어야 하는 줄"도 확인하는 항목**을 넣습니다(예: Step3-13b에서 `locked` 정의가 지워져 빌드가 실패한 일).
- 답변에서는 "확인한 근거(파일·함수)"와 "확인하지 못해 가정한 부분"을 나눠서 적습니다.
- 제외 대상: `backend/app/services/route_collector.py` (물류 경로 주기 갱신용, 권한과 무관).

---

## 9. 변경 이력 (P11)

| 단계 | 내용 |
|---|---|
| P11-a~c | 권한셋 테이블, 중앙 RULES + 미들웨어, 이메일 접근 규칙·초대 |
| Step3-2~5 | 권한셋 CRUD, 계정·초대 통합(사용자 탭), 초대 메일 발송 제한(045) |
| 043·044 | 도메인 규칙 폐지, 이메일 전용 제약 |
| Step3-7~8 | 화면 `useMe().is_admin` → `useCan`, 하위 prop `isAdmin` → `canEdit` |
| Step3-9 | 삭제 후 재초대 로그인 실패 수정, 로그인 거부 사유 표시, 라우터 판정 `require_admin`으로 통일 |
| Step3-10 | 차량 목록 C/D, 경로 갱신 정규식, `/me` `is_admin` 제거 |
| Step3-11 | 유령 행 숨김, 차량 하위 탭 C/D |
| Step3-12a/b | 인력 기본·계약·계정·차량·예외 C/U/D, check API = R |
| Step3-13a/b | 인센티브 쓰기 = U 통일, 근무 기록 삭제 = D |

남은 선택 작업: 사용자 메모 수정 기능(편집 창에 "다음 단계"로 표시된 부분).
