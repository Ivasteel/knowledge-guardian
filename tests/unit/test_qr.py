from kg import qr


def test_qr_roundtrip(tmp_path):
    p = tmp_path / "q.png"
    url = qr.make_qr_png("tok123", p)
    assert qr.decode_qr_png(p) == url
    assert qr.token_from_url(url) == "tok123"
