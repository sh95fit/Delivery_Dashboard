"""[P7-1a] 환불 사유 관리 — 입력 정리 · 변경 미리보기 (DB 없음)."""
from datetime import date

import pytest

from app.services import refund_reason_service as svc
from app.services import revenue_facts_calc as calc


def _rows(*memos):
    return [{"detail_id": i, "memo": m, "qty": 1, "amount_vat": 8800} for i, m in enumerate(memos, start=1)]


def _base():
    cats, kws = calc.default_taxonomy_rows()
    return cats, [{**k, "id": i} for i, k in enumerate(kws, start=1)]


def _cid(cats, name):
    return next(c["id"] for c in cats if c["name"] == name)


def test_add_keyword_moves_unclassified():
    cats, kws = _base()
    c2, k2 = calc.apply_keyword_change(cats, kws, add={"category_id": _cid(cats, "조리·식감"),
                                                      "keyword": "질김", "kind": "contains"})
    res = calc.change_impact(_rows("고기 질김", "이물질", "고기 질김"),
                             calc.build_taxonomy(cats, kws), calc.build_taxonomy(c2, k2), {}, {})
    assert res["changed"] == 2 and res["amount_vat"] == 17600 and res["more"] == 0
    assert res["groups"] == [{"memo_norm": "고기질김", "example": "고기 질김", "before": "미분류",
                              "after": "조리·식감", "n": 2, "qty": 2, "amount_vat": 17600}]
    assert len(kws) == 34                       # 원본은 그대로


def test_remove_exclude_makes_multi():
    cats, kws = _base()
    cancel = _cid(cats, "취소")
    kid = next(k["id"] for k in kws if k["category_id"] == cancel and k["kind"] == "exclude")
    c2, k2 = calc.apply_keyword_change(cats, kws, remove_id=kid)
    res = calc.change_impact(_rows("배송지연(취소)", "취소"),
                             calc.build_taxonomy(cats, kws), calc.build_taxonomy(c2, k2), {}, {})
    assert [(g["before"], g["after"], g["n"]) for g in res["groups"]] == [("배송지연", "복수사유", 1)]


def test_overridden_rows_do_not_change():
    cats, kws = _base()
    other = _cid(cats, "변질")
    c2, k2 = calc.apply_keyword_change(cats, kws, add={"category_id": _cid(cats, "조리·식감"),
                                                      "keyword": "질김", "kind": "contains"})
    tb, ta = calc.build_taxonomy(cats, kws), calc.build_taxonomy(c2, k2)
    assert calc.change_impact(_rows("고기 질김"), tb, ta, {}, {1: other})["changed"] == 0
    assert calc.change_impact(_rows("고기 질김"), tb, ta, {"고기질김": other}, {})["changed"] == 0


def test_norm_category():
    """[P7-1d] 대분류 = 목록에서 고른 id"""
    assert svc.norm_category("3", " 이물질 ", "50") == {"major_id": 3, "name": "이물질", "sort": 50}
    for bad in [(None, "x", 0), (0, "x", 0), ("품질", "x", 0), (1, "", 0), (1, "미분류", 0), (1, "복수사유", 0),
                (1, "x" * 21, 0), (1, "x", "a"), (1, "x", -1)]:
        with pytest.raises(ValueError):
            svc.norm_category(*bad)


def test_norm_keyword():
    assert svc.norm_keyword(" 질김 ", "contains") == ("질김", "contains")
    assert svc.norm_keyword("소스", None) == ("소스", "contains")
    for bad in [("", "contains"), ("()", "contains"), ("질김", "regex"), ("가" * 31, "contains")]:
        with pytest.raises(ValueError):
            svc.norm_keyword(*bad)


def test_check_range():
    svc.check_range(date(2026, 8, 1), date(2026, 12, 5))
    with pytest.raises(ValueError):
        svc.check_range(date(2026, 12, 5), date(2026, 8, 1))
    with pytest.raises(ValueError):
        svc.check_range(date(2025, 1, 1), date(2026, 12, 5))


def test_norm_major():
    """[P7-1d]"""
    assert svc.norm_major(" 배송 ", "10") == {"name": "배송", "sort": 10}
    for bad in [("", 0), ("x" * 11, 0), ("미분류", 0), ("복수", 0), ("배송", "a"), ("배송", 10000)]:
        with pytest.raises(ValueError):
            svc.norm_major(*bad)


def test_major_routes_need_sales_edit():
    from app.permissions import resolve
    assert resolve("/refund-reasons/majors", "POST") == ("sales", "U")
    assert resolve("/refund-reasons/majors/3", "DELETE") == ("sales", "U")
