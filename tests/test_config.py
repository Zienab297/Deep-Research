import certifi

from research import config


def test_broken_cert_file_falls_back_to_certifi(monkeypatch):
    monkeypatch.setenv("SSL_CERT_FILE", "/ucrt64/ssl/certs/does-not-exist.crt")
    config.repair_ssl_cert_env()
    assert config.os.environ["SSL_CERT_FILE"] == certifi.where()


def test_valid_cert_file_is_left_alone(monkeypatch, tmp_path):
    bundle = tmp_path / "bundle.crt"
    bundle.write_text("x")
    monkeypatch.setenv("SSL_CERT_FILE", str(bundle))
    config.repair_ssl_cert_env()
    assert config.os.environ["SSL_CERT_FILE"] == str(bundle)


def test_broken_cert_dir_is_removed(monkeypatch):
    monkeypatch.setenv("SSL_CERT_DIR", "/ucrt64/ssl/certs-missing")
    config.repair_ssl_cert_env()
    assert "SSL_CERT_DIR" not in config.os.environ


def test_unset_variables_stay_unset(monkeypatch):
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    monkeypatch.delenv("SSL_CERT_DIR", raising=False)
    config.repair_ssl_cert_env()
    assert "SSL_CERT_FILE" not in config.os.environ