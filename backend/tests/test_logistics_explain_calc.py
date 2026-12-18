from app.services import logistics_explain_calc as xc


def test_ratio_samples():
    rec = {(1, 2026, 11): 2000, (2, 2026, 11): 3000, (3, 2026, 11): 500, (4, 2026, 12): 900, (5, 2026, 11): 100}
    base = {(1, 2026, 11): 1000, (2, 2026, 11): 1000, (3, 2026, 11): 1000, (4, 2026, 12): 300, (5, 2026, 11): 0}
    ft = {1: "gasoline", 2: "diesel", 3: "ev", 4: "gasoline", 5: "gasoline"}
    out = xc.ratio_samples(rec, base, ft, {(2026, 11)})
    assert out["oil"]["ratio"] == 2.5 and out["oil"]["n"] == 2
    assert out["ev"]["ratio"] == 0.5 and out["ev"]["vehicles"] == 1
    assert xc.adj(1000, 2.5) == 2500 and xc.adj(1000, None) is None


def test_labor_rows():
    cells = [
        {"date": "2026-12-17", "manager_name": "A", "workers": [{"worker_id": 1, "kind": "actual", "labor": 100, "ot": 5}]},
        {"date": "2026-12-19", "manager_name": "A", "workers": [{"worker_id": 1, "kind": "monthly", "labor": 50, "ot": 0}]},
        {"date": "2026-12-18", "manager_name": "B", "workers": [{"worker_id": 1, "kind": "missing", "labor": 30, "ot": 0}]},
    ]
    r = xc.labor_rows(cells, {1: "홍"}, "2026-12-18")[0]
    assert (r["actual"], r["est"], r["ot"], r["missing"], r["days"]) == (100, 80, 5, 1, 3)
    assert r["accounts"][0] == {"account": "A", "amount": 150}
    assert [x["state"] for x in r["items"]] == ["확정", "예상", "예상"]
