from config_tester import update_config_with_working_outbounds


def test_update_config_orders_tested_proxy_outbounds_by_median_latency():
    config = {
        "outbounds": [
            {"type": "selector", "tag": "Proxy Selector", "outbounds": ["Best Ping", "slow", "fast", "direct"]},
            {"type": "direct", "tag": "direct"},
            {"type": "urltest", "tag": "Best Ping", "outbounds": ["slow", "fast"]},
            {"type": "vless", "tag": "slow"},
            {"type": "vless", "tag": "fast"},
        ]
    }
    working = [
        {"type": "vless", "tag": "fast"},
        {"type": "vless", "tag": "slow"},
    ]

    updated = update_config_with_working_outbounds(config, working)
    proxy_tags = [
        outbound["tag"]
        for outbound in updated["outbounds"]
        if outbound.get("type") == "vless"
    ]

    assert proxy_tags == ["fast", "slow"]
