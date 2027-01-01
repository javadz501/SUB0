<div align="center">

  <img src="SUB0.jpg" alt="SUB[0]" width="190">

  <h1>🧊 SUB[0] 🧊</h1>
  <p><strong>👇 TAP THE BUTTON BELOW TO OPEN THE LIVE DASHBOARD</strong></p>
  <a href="https://javadz501.github.io/SUB0/">
    <img src="https://img.shields.io/badge/❄️%20OPEN%20LIVE%20DASHBOARD-ICE%20BLUE-0EA5E9?style=for-the-badge&logo=icloud&logoColor=white" alt="❄️ Open SUB[0] Live Dashboard">
  </a>

</div>

*****

<div align="center">
  <h3>FREE PROXY CONFIGURATION COLLECTOR</h3>
  <p><strong>Collect · Validate · Organize · Publish</strong></p>
  <p>An automated pipeline for collecting publicly available proxy configurations, testing supported protocols, filtering duplicates, and publishing client-ready feeds.</p>
  <p>
    <a href="https://javadz501.github.io/SUB0/"><img src="https://img.shields.io/badge/LIVE-DASHBOARD-38BDF8?style=for-the-badge&logo=icloud&logoColor=white" alt="Live Dashboard"></a>
    <a href="https://github.com/javadz501/SUB0/actions"><img src="https://img.shields.io/badge/AUTOMATION-GITHUB%20ACTIONS-2563EB?style=for-the-badge&logo=githubactions&logoColor=white" alt="GitHub Actions"></a>
    <img src="https://img.shields.io/badge/XRAY-SUPPORTED-60A5FA?style=for-the-badge" alt="Xray Supported">
    <img src="https://img.shields.io/badge/SING--BOX-SUPPORTED-2DD4BF?style=for-the-badge" alt="sing-box Supported">
    <img src="https://img.shields.io/badge/CLASH-SUPPORTED-A78BFA?style=for-the-badge" alt="Clash Supported">
  </p>
  <p><sub>A continuously refreshed collection of public proxy endpoints. Free to access · Use with care.</sub></p>

</div>

---

## 🧊 Project Overview

**SUB[0]** automates the collection and processing of publicly available proxy configurations. It gathers source data, parses and deduplicates entries, tests supported protocols, converts usable results into client-compatible formats, and publishes subscription files.

### The processing pipeline

| **COLLECT** | **FILTER** | **TEST** | **PUBLISH** |
|:---:|:---:|:---:|:---:|
| Public sources | Parsing & deduplication | Protocol validation | Client-ready feeds |
| <sub>Gather</sub> | <sub>Clean</sub> | <sub>Check</sub> | <sub>Distribute</sub> |

### Core capabilities

| Capability | What it does |
|---|---|
| Automated collection | Retrieves publicly available proxy configurations from configured sources. |
| Parsing & normalization | Processes collected entries into a consistent internal representation. |
| Duplicate filtering | Removes duplicate configurations from generated outputs. |
| Protocol testing | Tests supported configurations using the available client tools. |
| Multi-client output | Generates feeds for Xray, sing-box, and Clash. |
| Scheduled processing | Runs through GitHub Actions on the configured schedule. |
| Direct subscriptions | Publishes raw configuration files for direct client import. |
| Country feed | Publishes one healthy, lowest-latency server for every detected country. |

## 🔹 Subscription Center

<div align="center"><strong>Choose your client · Select a feed · Import the subscription</strong></div>

Feed counts are maintained by the automated pipeline. Counts represent the latest values written to this README; availability and compatibility can change between runs.

<!-- SUB0_COUNTS_START -->
### Country

| Feed | Format | Servers | Link |
|:--|:--:|--:|:--:|
| **Best Server per Country** | `TXT` | Pending first pipeline run | [↗ Open feed](https://raw.githubusercontent.com/javadz501/SUB0/main/configs/country.txt) |

### Xray

| Feed | Format | Servers | Link |
|:--|:--:|--:|:--:|
| **Tested** | `TXT` | 156 | [↗ Open feed](https://raw.githubusercontent.com/javadz501/SUB0/main/configs/proxy_configs_tested.txt) |
| **Maximum** | `TXT` | 749 | [↗ Open feed](https://raw.githubusercontent.com/javadz501/SUB0/main/configs/proxy_configs_max.txt) |
| **Load-balanced · Maximum** | `JSON` | 611 | [↗ View config](https://raw.githubusercontent.com/javadz501/SUB0/main/configs/xray_loadbalanced_config_max.json) |

### sing-box

| Feed | Format | Servers | Link |
|:--|:--:|--:|:--:|
| **Tested** | `JSON` | 48 | [↗ View config](https://raw.githubusercontent.com/javadz501/SUB0/main/configs/singbox_configs_tested.json) |
| **Maximum** | `JSON` | 492 | [↗ View config](https://raw.githubusercontent.com/javadz501/SUB0/main/configs/singbox_configs_max.json) |
| **Secure** | `JSON` | 45 | [↗ View config](https://raw.githubusercontent.com/javadz501/SUB0/main/configs/singbox_configs_secure.json) |

### Clash

| Feed | Format | Servers | Link |
|:--|:--:|--:|:--:|
| **Tested** | `YAML` | 48 | [↗ View config](https://raw.githubusercontent.com/javadz501/SUB0/main/configs/clash_configs_tested.yaml) |
| **Maximum** | `YAML` | 492 | [↗ View config](https://raw.githubusercontent.com/javadz501/SUB0/main/configs/clash_configs_max.yaml) |
| **Secure** | `YAML` | 45 | [↗ View config](https://raw.githubusercontent.com/javadz501/SUB0/main/configs/clash_configs_secure.yaml) |
<!-- SUB0_COUNTS_END -->

> [!NOTE]
> Subscription links depend on the corresponding files being present and up to date on the `main` branch. A successful test is only a point-in-time result; it does not guarantee that a configuration will remain available or compatible.

### Feed profiles

- **Tested** — configurations that passed the pipeline’s available validation checks.
- **Country** — one best-performing, healthy server per detected country, ranked by median sing-box test latency.
- **Secure** — a curated output produced by the project’s configured filtering rules. This label is not a security guarantee.
- **Maximum** — the larger available candidate pool. It is not equivalent to the Tested or Secure feeds.

### Standard and MAX generation

- Standard feeds are capped at **666 tested configurations**.
- Scheduled and manual runs generate the standard feeds by default.
- MAX feeds are optional. To generate them, manually start **Run Config-Updater** and enable **Generate additional MAX configuration feeds**.
- MAX mode can process up to **10,000 candidates per enabled protocol** and may require substantially more runtime, CPU, memory, and network resources.
- Scheduled runs do **not** generate MAX feeds.

## 🚀 Quick Start

1. **Install a compatible client.** Choose Xray, sing-box, or a Clash-compatible client.
2. **Choose a feed.** Select the client and feed profile from the tables above.
3. **Import the subscription.** Copy the feed URL into the client’s subscription manager. If remote subscriptions are unsupported, open the raw file and import it manually.
4. **Refresh periodically.** Refresh the subscription to retrieve the latest published configurations.

## ⚙️ Automation & Update Pipeline

SUB[0] uses **GitHub Actions** to run its collection and publication workflow.

```text
                 PUBLIC SOURCES
                       │
                       ▼
              CONFIGURATION COLLECTION
                       │
                       ▼
                PARSING & CLEANUP
                       │
                       ▼
              DUPLICATE FILTERING
                       │
                       ▼
                PROTOCOL TESTING
                       │
                       ▼
             FORMAT & PROFILE OUTPUT
                       │
                       ▼
              VALIDATED FEED FILES
                       │
                       ▼
                 PUBLICATION
```

### Workflow details

| Setting | Configuration |
|---|---|
| Workflow | `Run Config-Updater` |
| Automation | GitHub Actions |
| Schedule | 08:00, 16:00, and 00:00 Tehran time |
| Manual execution | Available through the Actions interface |
| Standard mode | Default scheduled/manual processing |
| MAX mode | Manual opt-in; higher runtime and resource usage |

[![Open workflow runs](https://img.shields.io/badge/VIEW-WORKFLOW%20RUNS-2563EB?style=for-the-badge&logo=githubactions&logoColor=white)](https://github.com/javadz501/SUB0/actions)

Workflow definition: [`.github/workflows/update-configs.yml`](.github/workflows/update-configs.yml).

## 📁 Repository Layout

```text
SUB0/
├── .github/
│   ├── scripts/
│   └── workflows/
│       └── update-configs.yml
├── assets/
├── configs/
├── settings/
├── src/
├── tests/
├── requirements.txt
├── requirements-dev.txt
├── LICENSE
├── SUB0.jpg
└── README.md
```

This is a high-level view of the main project directories; additional files and generated outputs may be present.

## 🛡️ Security, Privacy & Reliability

Public proxy configurations are supplied on an **as-is** basis. Treat every public endpoint as untrusted unless you have independently verified its operator and security properties.

- **No availability guarantee:** Endpoints may become unavailable, change ownership, or stop working without notice.
- **Testing is limited:** A successful protocol test does not establish long-term reliability, operator trustworthiness, or privacy.
- **Traffic visibility:** Proxy operators may observe connection metadata and traffic that is not protected by appropriate end-to-end encryption.
- **Sensitive activity:** Do not use untrusted public proxies for banking, account recovery, confidential communications, or other sensitive activity.
- **Client compatibility:** Results may vary by client version, network environment, protocol implementation, and local restrictions.
- **Use encryption:** Prefer trusted services and end-to-end encryption for sensitive communications.

**A Tested or Secure label is a pipeline classification, not a promise of safety.** Review configurations and understand the risks before connecting.

## 🤝 Acknowledgments

SUB[0] is independently maintained and builds upon the original work of [Multi Proxy Config Fetcher](https://github.com/4n0nymou3/multi-proxy-config-fetcher).

The original project is credited under its MIT License. SUB[0] maintains its own implementation, configuration, automation, and project-specific modifications.

See the [LICENSE](LICENSE) file for licensing terms.

## 📜 License

This repository is distributed under the **MIT License**. The license text and its required copyright and permission notices are provided in [`LICENSE`](LICENSE).

The original upstream attribution and applicable license notices must be retained in copies or substantial portions of the software.

---

<div align="center">
  <h2>❄️ SUB[0] ❄️</h2>
  <strong>Collect · Validate · Organize · Publish</strong>
  <br>
  <sub>Automated collection and testing of publicly available proxy configurations.</sub>
</div>
