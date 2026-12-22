"""[P8-b-1c] 매출·비용 분석 묶음 설정 — 순수 함수 (DB 없음, 단위 테스트 대상).

- 시스템은 자동으로 묶지 않는다. 담당자가 지정한 것만 적용
  (같은 주소라도 층별 다른 고객사, 이름이 비슷해도 체인·지점일 수 있음 — 측정 2026-12-22)
- same   = 같은 고객사 (이름만 나눠 등록) : 구성원 account_id → 대표 target_account_id. 순위 1줄 · 상세 = 구성원 전체
- attach = 부속 배송지 (본 배송에 함께 감) : address_id → 본 배송지 target_address_id. 지도 점 합침
- keep   = 묶지 않음 결정 기록 (후보에 다시 안 뜸)
- 표시 기준만 바뀜: 물류비·매출 관리·저장값 불변, 묶기 전후 합계 동일
"""
from __future__ import annotations

from app.services.analysis_calc import _key

KINDS = ("same", "attach", "keep")
KIND_LABEL = {"same": "같은 고객사", "attach": "부속 배송지", "keep": "묶지 않음"}


def _id(v, what: str) -> int:
    try:
        n = int(v)
    except (TypeError, ValueError):
        raise ValueError(f"{what} 번호가 올바르지 않습니다") from None
    if n <= 0:
        raise ValueError(f"{what} 번호가 올바르지 않습니다")
    return n


def check(kind, body: dict, active: list[dict]) -> dict:
    """입력 검증 → 저장할 값. active = 삭제 안 된 설정 행 (연쇄 묶음·중복 방지)."""
    if kind not in KINDS:
        raise ValueError("설정 종류가 올바르지 않습니다")
    label = (body.get("label") or "").strip() or None
    memo = (body.get("memo") or "").strip() or None
    if label and len(label) > 100:
        raise ValueError("표시 이름은 100자 이내로 입력하세요")
    out = {"kind": kind, "account_id": None, "target_account_id": None,
           "address_id": None, "target_address_id": None, "label": label, "memo": memo}
    if kind == "attach":
        a, t = _id(body.get("address_id"), "부속 배송지"), _id(body.get("target_address_id"), "본 배송지")
        if a == t:
            raise ValueError("부속 배송지와 본 배송지가 같습니다")
        att = [r for r in active if r["kind"] == "attach"]
        if any(r["address_id"] == a for r in att):
            raise ValueError("이미 부속으로 지정된 배송지입니다")
        if any(r["address_id"] == t for r in att):
            raise ValueError("본 배송지가 다른 배송지의 부속입니다 — 그 본 배송지를 지정하세요")
        if any(r["target_address_id"] == a for r in att):
            raise ValueError("이 배송지에 붙은 부속 배송지가 있습니다 — 먼저 해제하세요")
        out.update(address_id=a, target_address_id=t)
        return out
    a, t = _id(body.get("account_id"), "고객사"), _id(body.get("target_account_id"), "대표 고객사")
    if a == t:
        raise ValueError("같은 고객사끼리는 지정할 수 없습니다")
    keep = [r for r in active if r["kind"] == "keep"]
    pair = {a, t}
    if kind == "keep":
        if any({r["account_id"], r["target_account_id"]} == pair for r in keep):
            raise ValueError("이미 '묶지 않음'으로 기록된 조합입니다")
        out.update(account_id=min(a, t), target_account_id=max(a, t))
        return out
    if any({r["account_id"], r["target_account_id"]} == pair for r in keep):
        raise ValueError("'묶지 않음'으로 기록된 조합입니다 — 그 기록을 먼저 해제하세요")
    same = [r for r in active if r["kind"] == "same"]
    if any(r["account_id"] == a for r in same):
        raise ValueError("이미 다른 묶음에 들어 있는 고객사입니다")
    if any(r["account_id"] == t for r in same):
        raise ValueError("대표 고객사가 다른 묶음의 구성원입니다 — 그 대표를 지정하세요")
    if any(r["target_account_id"] == a for r in same):
        raise ValueError("이 고객사는 다른 묶음의 대표입니다 — 먼저 해제하세요")
    out.update(account_id=a, target_account_id=t)
    return out


class Links:
    """삭제 안 된 설정 행 → 계산용 매핑."""

    def __init__(self, rows):
        self.rows = sorted((dict(r) for r in rows), key=lambda r: int(r.get("id") or 0))
        self.amap = {int(r["account_id"]): int(r["target_account_id"]) for r in self.rows if r["kind"] == "same"}
        self.dmap = {int(r["address_id"]): int(r["target_address_id"]) for r in self.rows if r["kind"] == "attach"}
        self.groups: dict = {}
        self._labels: dict = {}
        for r in self.rows:
            if r["kind"] != "same":
                continue
            t = int(r["target_account_id"])
            self.groups.setdefault(t, [t]).append(int(r["account_id"]))
            if r.get("label") and t not in self._labels:
                self._labels[t] = r["label"]

    def rep(self, k):
        return self.amap.get(k, k)

    def acc_key(self, r) -> int:
        return self.rep(_key(r.get("account_id")))

    def members_of(self, k: int) -> list:
        return sorted(self.groups.get(k, [k]))

    def member_ids(self) -> list:
        return sorted({m for ms in self.groups.values() for m in ms})

    def labels(self) -> dict:
        return dict(self._labels)

    def sum_by_rep(self, d) -> dict:
        out: dict = {}
        for k, v in (d or {}).items():
            kk = self.rep(int(k)) if k is not None else k
            out[kk] = out.get(kk, 0) + int(v or 0)
        return out

    def _remap(self, r: dict, places, mark: bool) -> dict:
        y = r
        a = r.get("address_id")
        if a is not None and int(a) in self.dmap and (places is None or self.dmap[int(a)] in places):
            y = {**y, "address_id": self.dmap[int(a)]}
            if mark:
                y["attached"] = True
        k = r.get("account_id")
        if k is not None and int(k) in self.amap:
            y = {**y, "account_id": self.amap[int(k)]}
        return y

    def remap_lines(self, lines, places=None) -> list:
        """지도 배분 줄 (순서 유지 = 공통비 몫 목록과 짝). 본 배송지에 좌표가 없으면 그대로."""
        return [self._remap(r, places, True) for r in lines]

    def remap_rev(self, rows, places=None) -> list:
        return [self._remap(r, places, False) for r in rows]

    def remap_places(self, groups, revenue):
        """고객사 순위 통합 배송 건 재료 → 대표 고객사 기준 (주소 묶음은 그대로)."""
        if not self.amap:
            return groups, revenue

        def acc(r):
            k = r.get("account_id")
            return {**r, "account_id": self.amap[int(k)]} if k is not None and int(k) in self.amap else r
        by_acc, by_place = revenue
        b2: dict = {}
        for (k, p), v in by_acc.items():
            kk = (self.rep(k), p)
            b2[kk] = b2.get(kk, 0) + v
        return [[acc(r) for r in g] for g in groups], (b2, by_place)

    def decorate(self, rows, names: dict) -> int:
        """순위 행에 묶음 정보 (group.label · members). 반환 = 묶음 행 수."""
        n = 0
        for r in rows:
            k = r.get("key")
            if k not in self.groups:
                continue
            lab = self._labels.get(k)
            r["group"] = {"label": lab or r.get("name"),
                          "members": [{"key": m, "name": names.get(m) or f"고객사 {m}"} for m in self.members_of(k)]}
            if lab:
                r["name"] = lab
            n += 1
        return n
# END analysis_links_calc.py
