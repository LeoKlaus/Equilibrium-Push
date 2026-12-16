from relay.config import apns_config_from_env


def test_complete_configuration(tmp_path):
    key = tmp_path / "key.p8"
    key.write_text("key")
    env = {"APNS_KEY_ID": "K", "APNS_TEAM_ID": "T", "APNS_BUNDLE_ID": "me.example", "APNS_KEY_PATH": str(key)}

    config = apns_config_from_env(env)

    assert config is not None
    assert (config.key_id, config.team_id, config.bundle_id, config.key_path) == ("K", "T", "me.example", key)


def test_missing_values_are_reported(tmp_path, caplog):
    env = {"APNS_KEY_ID": "K", "APNS_KEY_PATH": str(tmp_path / "missing.p8")}

    assert apns_config_from_env(env) is None
    assert "APNS_TEAM_ID" in caplog.text
    assert "APNS_BUNDLE_ID" in caplog.text
    assert "missing.p8" in caplog.text
