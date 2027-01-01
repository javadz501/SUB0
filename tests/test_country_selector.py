from country_selector import (
    build_tag_to_config,
    decode_flag_to_country_code,
    select_best_by_country,
)


def test_decode_flag_to_country_code_accepts_any_detected_country():
    assert decode_flag_to_country_code("🇧🇷") == "BR"
    assert decode_flag_to_country_code("🇺🇸") == "US"
    assert decode_flag_to_country_code("🏳️") == ""


def test_select_best_by_country_uses_fastest_tested_outbound_and_dynamic_countries():
    brazil_fast = "vless://11111111-1111-1111-1111-111111111111@203.0.113.10:443?security=tls#BrazilFast"
    usa_fast = "vless://22222222-2222-2222-2222-222222222222@198.51.100.10:443?security=tls#USAFast"
    brazil_slow = "vless://33333333-3333-3333-3333-333333333333@203.0.113.20:443?security=tls#BrazilSlow"
    configs = [brazil_fast, usa_fast, brazil_slow]
    tag_map = build_tag_to_config(configs)

    tested = {
        "outbounds": [
            {"type": "vless", "tag": "BrazilFast #1", "server": "203.0.113.10", "server_port": 443},
            {"type": "vless", "tag": "USAFast #2", "server": "198.51.100.10", "server_port": 443},
            {"type": "vless", "tag": "BrazilSlow #3", "server": "203.0.113.20", "server_port": 443},
        ]
    }
    cache = {
        "203.0.113.10": ["🇧🇷", "Brazil"],
        "198.51.100.10": ["🇺🇸", "United States"],
        "203.0.113.20": ["🇧🇷", "Brazil"],
    }

    selected = select_best_by_country(configs, cache, tested)

    assert list(selected) == ["BR", "US"]
    assert selected["BR"].endswith("#BR%20-%20BrazilFast")
    assert selected["US"].endswith("#US%20-%20USAFast")
    assert selected["BR"] != brazil_slow
    assert tag_map["BrazilFast #1"] == brazil_fast


def test_tag_mapping_matches_the_converter_protocol_counters():
    config = "vless://11111111-1111-1111-1111-111111111111@203.0.113.10:443?security=tls#Example"
    assert build_tag_to_config([config]) == {"Example #1": config}
