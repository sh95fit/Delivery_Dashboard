"""[P8-b-2j-6] 노선 영역 = 자주 가는 배송지 주변을 이은 둥근 영역."""
from app.services import analysis_map_calc as mc


def test_blob_core_by_visits():
    pts = [(37.50, 127.00, 50), (37.60, 127.10, 40), (37.70, 127.30, 1)]
    keep, out_n, share = mc.blob_core(pts)
    assert (37.60, 127.10) in keep and len(keep) == 2, keep   # 멀어도 자주 가면 포함
    assert out_n == 1 and 0 < share < 5, (out_n, share)
    assert mc.blob_core([]) == ([], 0, 0.0)


def test_blob_joins_near_splits_far():
    near, _ = mc.blob([(37.5000, 127.0000), (37.5072, 127.0000)])   # 약 800m
    far, _ = mc.blob([(37.5000, 127.0000), (37.5300, 127.0000)])    # 약 3.3km
    assert len(near) == 1, ("가까운 두 곳 덩어리 수", len(near))
    assert len(far) == 2, ("먼 두 곳 덩어리 수", len(far))
    assert all(r[0] == r[-1] and len(r) > 8 for r in near + far), [len(r) for r in near + far]
    one, cells = mc.blob([(37.5, 127.0)])
    km2 = len(cells) * mc.BLOB_CELL_KM2
    assert len(one) == 1 and 0.1 < km2 < 0.3, ("배송지 1곳 영역", len(one), km2)   # 반경 약 250m
    assert mc.blob([]) == ([], set())
