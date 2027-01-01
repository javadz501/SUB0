
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
README = ROOT / "README.md"
CONFIGS = ROOT / "configs"

START_MARKER = "<!-- SUB0_COUNTS_START -->"
END_MARKER = "<!-- SUB0_COUNTS_END -->"

EXCLUDED_SINGBOX_TYPES = {
    "selector",
    "urltest",
    "direct",
    "block",
    "dns",
}

def count_xray(filename="proxy_configs_tested.txt"):
    path = CONFIGS / filename
    lines = path.read_text(encoding="utf-8").splitlines()

    return sum(
        1 for line in lines
        if line.strip()
        and not line.lstrip().startswith("#")
        and not line.lstrip().startswith("//")
    )

def count_singbox(filename):
    path = CONFIGS / filename
    data = json.loads(path.read_text(encoding="utf-8"))

    if not isinstance(data, dict):
        raise ValueError(f"Invalid sing-box structure: {filename}")

    outbounds = data.get("outbounds")

    if not isinstance(outbounds, list):
        raise ValueError(f"Missing outbounds list: {filename}")

    proxies = [
        item for item in outbounds
        if isinstance(item, dict)
        and item.get("type") not in EXCLUDED_SINGBOX_TYPES
    ]

    if not proxies:
        raise ValueError(f"No proxy outbounds found: {filename}")

    return len(proxies)

def count_xray_json(filename):
    path = CONFIGS / filename
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("outbounds"), list):
        raise ValueError(f"Invalid Xray structure: {filename}")
    proxies = [
        item for item in data["outbounds"]
        if isinstance(item, dict)
        and item.get("tag") not in {"direct", "block", "dns-out"}
        and item.get("protocol") not in {"freedom", "blackhole", "dns"}
    ]
    if not proxies:
        raise ValueError(f"No Xray proxy outbounds found: {filename}")
    return len(proxies)

def count_clash(filename):
    path = CONFIGS / filename

    # Current generated Clash files use JSON-compatible YAML.
    data = json.loads(path.read_text(encoding="utf-8"))

    if not isinstance(data, dict):
        raise ValueError(f"Invalid Clash structure: {filename}")

    proxies = data.get("proxies")

    if not isinstance(proxies, list):
        raise ValueError(f"Missing proxies list: {filename}")

    return len(proxies)

def main():
    counts = {
        "country": count_xray("country.txt"),
        "xray": count_xray(),
        "xray_max": count_xray("proxy_configs_max.txt"),
        "xray_balanced_max": count_xray_json("xray_loadbalanced_config_max.json"),
        "singbox_tested": count_singbox(
            "singbox_configs_tested.json"
        ),
        "singbox_max": count_singbox("singbox_configs_max.json"),
        "clash_max": count_clash("clash_configs_max.yaml"),
        "singbox_secure": count_singbox(
            "singbox_configs_secure.json"
        ),
        "clash_tested": count_clash(
            "clash_configs_tested.yaml"
        ),
        "clash_secure": count_clash(
            "clash_configs_secure.yaml"
        ),
    }

    rows = [
        "### Country",
        "",
        "| Feed | Format | Servers | Link |",
        "|:--|:--:|--:|:--:|",
        f"| **Best Server per Country** | `TXT` | {counts['country']} | [↗ Open feed](https://raw.githubusercontent.com/javadz501/SUB0/main/configs/country.txt) |",
        "",
        "### Xray",
        "",
        "| Feed | Format | Servers | Link |",
        "|:--|:--:|--:|:--:|",
        f"| **Tested** | `TXT` | {counts['xray']} | [↗ Open feed](https://raw.githubusercontent.com/javadz501/SUB0/main/configs/proxy_configs_tested.txt) |",
        f"| **Maximum** | `TXT` | {counts['xray_max']} | [↗ Open feed](https://raw.githubusercontent.com/javadz501/SUB0/main/configs/proxy_configs_max.txt) |",
        f"| **Load-balanced · Maximum** | `JSON` | {counts['xray_balanced_max']} | [↗ View config](https://raw.githubusercontent.com/javadz501/SUB0/main/configs/xray_loadbalanced_config_max.json) |",
        "",
        "### sing-box",
        "",
        "| Feed | Format | Servers | Link |",
        "|:--|:--:|--:|:--:|",
        f"| **Tested** | `JSON` | {counts['singbox_tested']} | [↗ View config](https://raw.githubusercontent.com/javadz501/SUB0/main/configs/singbox_configs_tested.json) |",
        f"| **Maximum** | `JSON` | {counts['singbox_max']} | [↗ View config](https://raw.githubusercontent.com/javadz501/SUB0/main/configs/singbox_configs_max.json) |",
        f"| **Secure** | `JSON` | {counts['singbox_secure']} | [↗ View config](https://raw.githubusercontent.com/javadz501/SUB0/main/configs/singbox_configs_secure.json) |",
        "",
        "### Clash",
        "",
        "| Feed | Format | Servers | Link |",
        "|:--|:--:|--:|:--:|",
        f"| **Tested** | `YAML` | {counts['clash_tested']} | [↗ View config](https://raw.githubusercontent.com/javadz501/SUB0/main/configs/clash_configs_tested.yaml) |",
        f"| **Maximum** | `YAML` | {counts['clash_max']} | [↗ View config](https://raw.githubusercontent.com/javadz501/SUB0/main/configs/clash_configs_max.yaml) |",
        f"| **Secure** | `YAML` | {counts['clash_secure']} | [↗ View config](https://raw.githubusercontent.com/javadz501/SUB0/main/configs/clash_configs_secure.yaml) |",
    ]

    content = README.read_text(encoding="utf-8")

    if content.count(START_MARKER) != 1:
        raise ValueError("README must contain exactly one start marker.")

    if content.count(END_MARKER) != 1:
        raise ValueError("README must contain exactly one end marker.")

    pattern = re.compile(
        re.escape(START_MARKER)
        + r".*?"
        + re.escape(END_MARKER),
        re.DOTALL,
    )

    replacement = (
        START_MARKER
        + "\n"
        + "\n".join(rows)
        + "\n"
        + END_MARKER
    )

    updated = pattern.sub(replacement, content)

    if updated == content:
        print("Subscription counts are already up to date.")
        return

    README.write_text(updated, encoding="utf-8")

    print("Updated subscription configuration counts:")
    for name, value in counts.items():
        print(f"{name}: {value}")

if __name__ == "__main__":
    main()
