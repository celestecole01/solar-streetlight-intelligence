from app.services.peers import peer_compare


def pole(uid, wh, rated=20, cov=95, az=180):
    return {"uid": uid, "generated_wh": wh, "panel_rated_w": rated, "coverage_pct": cov, "azimuth_deg": az}


def test_isolated_decline_is_flagged_but_not_called_damage():
    r = {x["uid"]: x for x in peer_compare([pole("a", 60), pole("b", 100), pole("c", 98), pole("d", 102), pole("e", 101)])}
    assert r["a"]["status"] == "isolated_deviation" and r["a"]["residual_pct"] < -15
    assert r["b"]["status"] == "within_peer_range"
    assert any("damaged panel" in s for s in r["a"]["limitations"])


def test_system_wide_drop_is_not_isolated():
    r = peer_compare([pole(u, 50) for u in "abcde"])
    assert all(x["status"] == "within_peer_range" for x in r)


def test_incompatible_peers_and_low_coverage():
    r = {x["uid"]: x for x in peer_compare([pole("a", 100), pole("b", 100, rated=50), pole("c", 100, az=90),
                                            pole("d", 100), pole("e", 10, cov=20)])}
    assert r["a"]["status"] == "insufficient_peers"
    assert r["e"]["status"] == "insufficient_data_coverage"
