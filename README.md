<img width="1412" height="62" alt="Carbon" src="https://github.com/user-attachments/assets/1d63753c-a391-44d9-a4b8-ee667545bcae" />

# Carbon

**Want to mine?** Start with **[SN116 `Carbon-JAX v3.2` Starter Kits](kits/README.md)** · **[`v3.2` Migration Guide & Challenge Specs](SN116_CARBON_JAX_V3_UPGRADE.md)** · **[273-Code Refusal & Troubleshooting Guide](REFUSAL_CODES_V3.md)** · **[Mining on Carbon](docs/MINING.md)** · **[Live Leaderboard](https://dashboard.carbonphysics.ai)**.

## SN116 Mainnet `Carbon-JAX v3.2` Starter Kits (12 Live Challenges · Fixed `mainnet-winner-v18` Weights · `100` Tries/Day · `0.0125 TAO` Fee · `1` In-Flight/Hotkey)

| Challenge | Contract | Starter Kit | Public Spec & Training Data | Live Validator Door |
| :--- | :--- | :--- | :--- | :--- |
| **`ai-coldplate-nextstate-twin` `1.2`** | `StateSpaceSpec` (`float64`, `v3.2`) | [`kits/coldplate-twin-template-1.2/`](kits/coldplate-twin-template-1.2/) | [`kits/ai_coldplate_nextstate_twin_1_2/`](kits/ai_coldplate_nextstate_twin_1_2/) | `https://coldplate-1-2.carbonphysics.ai` |
| **`sic-power-inverter-electrothermal-busbar` `1.0`** | `ComponentSpec` (`float64`, `v3.2`) | [`kits/sic-inverter-template-1.0/`](kits/sic-inverter-template-1.0/) | [`kits/sic-power-inverter-electrothermal-busbar-1.0/`](kits/sic-power-inverter-electrothermal-busbar-1.0/) | `https://sic-1-0.carbonphysics.ai` |
| **`f08-ribbed-bracket` `2.3`** | `ComponentSpec` (`float64`, `v3.2`) | [`kits/rb-template-2.3/`](kits/rb-template-2.3/) | [`kits/f08_ribbed_bracket_2_3/`](kits/f08_ribbed_bracket_2_3/) | `https://rb-2-3.carbonphysics.ai` |
| **`electric-motor-magnetics` `1.13`** | `ComponentSpec` (`float64`, `v3.2`) | [`kits/motor-template-1.13/`](kits/motor-template-1.13/) | [`kits/motor_1_13/`](kits/motor_1_13/) | `https://motor-1-13.carbonphysics.ai` |
| **`cowos-pinfin-jet-coldplate` `1.1`** | `ComponentSpec` (`float64`, `v3.2`) | [`kits/cowos-pinfin-jet-coldplate-template-1.1/`](kits/cowos-pinfin-jet-coldplate-template-1.1/) | [`kits/cowos-pinfin-jet-coldplate-1.1/`](kits/cowos-pinfin-jet-coldplate-1.1/) | `https://cowos-1-1.carbonphysics.ai` |
| **`package-warpage-tim-mechanics` `1.1`** | `ComponentSpec` (`float64`, `v3.2`) | [`kits/package-warpage-tim-mechanics-template-1.1/`](kits/package-warpage-tim-mechanics-template-1.1/) | [`kits/package-warpage-tim-mechanics-1.1/`](kits/package-warpage-tim-mechanics-1.1/) | `https://warpage-1-1.carbonphysics.ai` |
| **`strainwave-flexspline-mechanics` `1.0`** | `ComponentSpec` (`float64`, `v3.2`) | [`kits/strainwave-flexspline-mechanics-template-1.0/`](kits/strainwave-flexspline-mechanics-template-1.0/) | [`kits/strainwave-flexspline-mechanics-1.0/`](kits/strainwave-flexspline-mechanics-1.0/) | `https://flexspline-1-0.carbonphysics.ai` |
| **`cycloidal-gear-tooth-elastohydrodynamic-contact` `1.0`** | `ComponentSpec` (`float64`, `v3.2`) | [`kits/cycloidal-template-1.0/`](kits/cycloidal-template-1.0/) | [`kits/cycloidal-gear-tooth-elastohydrodynamic-contact-1.0/`](kits/cycloidal-gear-tooth-elastohydrodynamic-contact-1.0/) | `https://cycloidal-1-0.carbonphysics.ai` |
| **`qdd-active-notch-thermal-simplex-policy` `1.1`** | `PolicySpec` (`float64`, `v3.2`) | [`kits/qdd-policy-template-1.1/`](kits/qdd-policy-template-1.1/) | [`kits/qdd_active_notch_thermal_simplex_policy_1_1/`](kits/qdd_active_notch_thermal_simplex_policy_1_1/) | `https://qdd-policy-1-1.carbonphysics.ai` |
| **`two-phase-microchannel-boiling-coldplate` `1.0`** | `ComponentSpec` (`float64`, `v3.2`) | [`kits/boiling-template-1.0/`](kits/boiling-template-1.0/) | [`kits/two-phase-microchannel-boiling-coldplate-1.0/`](kits/two-phase-microchannel-boiling-coldplate-1.0/) | `https://boiling-1-0.carbonphysics.ai` |
| **`rack-cdu-manifold-uqd-maldistribution` `1.2`** | `ComponentSpec` (`float64`, `v3.2`) | [`kits/manifold-template-1.2/`](kits/manifold-template-1.2/) | [`kits/rack_cdu_manifold_uqd_maldistribution_1_2/`](kits/rack_cdu_manifold_uqd_maldistribution_1_2/) | `https://manifold-1-2.carbonphysics.ai` |
| **`cross-roller-bearing-tilt-contact` `1.2`** | `ComponentSpec` (`float64`, `v3.2`) | [`kits/bearing-template-1.2/`](kits/bearing-template-1.2/) | [`kits/cross_roller_bearing_tilt_contact_1_2/`](kits/cross_roller_bearing_tilt_contact_1_2/) | `https://bearing-1-2.carbonphysics.ai` |

**Custom model discovery and design for Physics AI.**

Carbon focuses on discovering and designing fast physics models for specific engineering problems. Engineering teams bring the predictions they need, the conditions that matter and the decisions a model must support. Researchers and AI agents explore model-building methods; Carbon's evaluators independently rebuild and test candidates against reference physics, with the model producer kept outside the official grading process.

Fast physics models approximate expensive simulations. An engineer might use one to compare battery charging protocols, explore a cooling design, or optimize an electric motor. Speed makes more design iterations possible. The engineer still needs evidence that the model predicts the right quantities under the conditions that matter.

Carbon brings competitive model discovery and independent evaluation into one system. This repository contains the implementation, scientific contracts, development studies, and commercial plan.

**Mining? [Connect your agent](carbon/miner_mcp/README.md#connect-your-agent).** · [Protocol vaults & emissions](docs/PROTOCOL_VAULTS.md) · [Vault contracts](contracts/vaults/) · [Project status](docs/publications/PROJECT_STATUS.md) · [Business and market](Business/Investor_Positioning_and_Market.md) · [Miner MCP](carbon/miner_mcp/README.md) · [Development setup](docs/DEVELOPMENT.md) · [Brand guide](brand/README.md) · [Website](https://carbonphysics.ai)

## How Carbon works

1. **Define the engineering job.** Specify the model's inputs, outputs, operating conditions, and the decision it should support.
2. **Establish the exam.** Check the reference solver or measurements, define physical requirements, and register the evaluation rules before testing candidates.
3. **Open the research.** Miners, human researchers, and agents explore methods using public research material and compatible tools. They submit a reproducible construction recipe within the challenge's supported vocabulary.
4. **Rebuild and evaluate.** Evaluators reconstruct candidates under a pinned environment and compare their predictions with reference results. Official evaluation cases remain separate from miner practice.
5. **Recognize useful progress.** A candidate must satisfy mandatory checks before its performance can count toward an improvement. Reward routing follows a separate policy.

Each challenge defines its own scientific test. A high average accuracy cannot cancel a mandatory physical failure, and winning a research competition does not establish fitness for an engineering deployment. A customer deployment needs evidence for its particular model, operating conditions, and use.

The initial implementation uses constrained model-building recipes. Broader model families and construction programs remain extensions of that approach, with the same separation between research and grading.

## Current development

**As of 28 September 2026, Carbon is in development and testnet work.** The repository includes reconstruction and evaluation software, Bittensor integration tested on a local network, a development testnet publication record, miner research tools, and numerical studies. These have different levels of evidence; Carbon has not established production-qualified challenges or a production reward network.

The planned launch portfolio is:

| Challenge | Engineering objective | Current position |
|---|---|---|
| Battery fast charging and ageing | Predict voltage, temperature, plating margin, and capacity under different charging conditions | First launch focus. Reference studies, reconstruction, development evaluation, and miner research services exist; deployment and qualification work continues. |
| AI-chip cold plates | Explore cooling performance and pressure drop for bounded channel designs | Reference-toolchain verification, including a simplified conjugate heat-transfer case; a full cold-plate challenge remains in development. |
| Electric motors | Predict torque and magnetic behavior for a bounded motor topology | Feasibility assessment; benchmark and reference validation remain ahead. |
| Silicon photonics | Predict optical coupling for a bounded device family | Reference diagnostics; phase convention and convergence require further work. |

Burgers' equation remains a development testbed for the reconstruction and evaluation pipeline. It is not the current commercial launch portfolio.

The [project status and evidence guide](docs/publications/PROJECT_STATUS.md) links each statement to the relevant code or study, including limitations and the next milestones.

## Research tools

Carbon provides two interfaces to the same research operations:

- **Miner Control Center / Launchpad:** a local browser interface for challenge selection, campaign controls, research settings, and permitted evidence.
- **Miner MCP:** a Model Context Protocol interface for external agents and clients, including onboarding reads, campaign operations, and research tools.

Researchers can use public material, run supported experiments, inspect results, and submit a frozen candidate through the development path. Available models and compute depend on the challenge and configured host. The complete hosted battery journey is still an integration milestone; a visible UI or an installed adapter does not establish that journey.

See the [MCP guide](carbon/miner_mcp/README.md), [Control Center programme](docs/development/CONTROL_CENTER_PROGRAMME.md), and [research environment standard](docs/development/RESEARCH_ENVIRONMENT_STANDARD.md). The standard records available provisions and remaining gaps, including the battery generator/reference kit.

## Commercial model

Carbon's commercial focus is **custom model discovery and design**. An engineering team brings a modeling problem, such as predicting cooling performance across a design range or comparing motor geometries. Carbon scopes the required outputs, constraints, reference access and success criteria, then proposes a bounded discovery and development program.

**Sponsored Discovery** searches for useful model-building approaches through competitive research. **Model Development** designs and develops a reproducible candidate around the agreed problem. Independent reconstruction and evaluation are part of that work: they establish what each candidate achieves, where it fails and whether it improves on the relevant baseline.

The intended delivery is the agreed candidate model or construction method, reproducibility material and evaluation findings, subject to feasibility and agreed rights. A program can also conclude that no suitable candidate was found. Contracts define those outcomes before work starts; Carbon does not guarantee a scientific improvement.

Qualification for a specific use, workflow integration and lifecycle support are potential follow-on services. Repeated customer needs can justify software, APIs and reusable infrastructure. **Evidence Audit** remains a complementary option for an existing model, not the default entry point or a prerequisite for discovery.

Customers can keep their existing simulation and design tools. This is the [20 November commercial direction](.agent/decisions/2026-11-20-OWNER-CUSTOM-MODEL-DISCOVERY-DESIGN-01.md), not a claim of universal model support, paid demand or customer-qualified delivery. The development summary above is a dated September snapshot.

[Products and revenue](Business/Product_and_Revenue_Architecture.md) · [Go-to-market](Business/Go_To_Market.md) · [Business plan](Business/Business_Plan.md)

## Why Bittensor

Bittensor provides a network for researcher participation and incentives. Carbon defines the physics task, evaluation rules, and evidence required for a candidate to count as an improvement. Chain consensus does not determine physical truth.

The network thesis is that independent researchers and agents can explore more useful approaches than Carbon could develop with one internal team. Carbon must test that thesis against the cost, speed, and quality of credible alternatives.

Live Subnet 116 emissions follow a deterministic 4-rung waterfall: active **Challenge Kings** (Rung 1), **Miner Hold Bonus** (Rung 2), the keyless **Carbon Community Treasury Vault** (`UID 498` & `UID 499`, Rung 3, governed on-chain by `CarbonCouncil`), the keyless **Carbon Loyalty Vault** (`UID 250` & `UID 251`, Rung 4, non-custodial holder loyalty distribution vault), and **burn** (`UID 0`). Both vaults are immutable, non-upgradeable Finney EVM contracts whose Substrate coldkeys have no private keys and no team-withdrawal functions. See [Protocol Vaults & Emissions](docs/PROTOCOL_VAULTS.md) and [`contracts/vaults/`](contracts/vaults/) for the full UID registry, Solidity source code, and byte-for-byte Finney bytecode verification commands.

The company's commercial plan is to use the subnet as a research team and pay for useful output through Alpha buyback and burn. This remains a planned commercial mechanism, with implementation and review outstanding. Company revenue, network rewards, and Alpha ownership are distinct.

## Explore the repository

| Start here | Read for |
|---|---|
| [Protocol vaults & emissions](docs/PROTOCOL_VAULTS.md) | SN116 non-miner UID registry (`UID 498`/`499` Community Treasury, `UID 250`/`251` Loyalty Vault), keyless coldkey proofs, and anti-drain security invariants |
| [Vault smart contracts](contracts/vaults/) | Verbatim deployed Solidity source (`CarbonCouncil`, `CarbonTreasuryVault`, `CarbonLoyaltyVault`) and live Finney bytecode verifier |
| [Project status](docs/publications/PROJECT_STATUS.md) | Implemented capabilities, research evidence, open work, and launch milestones |
| [Business overview](Business/README.md) | Customers, products, company economics, and market position |
| [Brand and identity](brand/README.md) | Brand & Identity Guide v4, logo assets, typography, colour tokens, voice, and IP/disclosure rules |
| [Protocol specification](SPEC.md) | Architecture and links to the domain specifications |
| [Challenge readiness](docs/development/CHALLENGE_READINESS.md) | Per-challenge reference, cost, and review records |
| [Development Hub](docs/development/carbon_hub/orientation/START_HERE.md) | Implementation map and engineering workstreams |
| [Publications](docs/publications/README.md) | Current reading guide and historical paper records |
| [Constitution](CONSTITUTION.md) | Scientific, business, and implementation responsibilities |

## Development Hub

Use the [GitHub reading guide](docs/development/carbon_hub/orientation/START_HERE.md) to explore the implementation map. The [HTML Hub](docs/development/carbon_hub/index.html) opens as a local file after cloning; GitHub's file view does not host it. The Hub was retired on 2026-10-03 (OWNER-WORKFLOW-SPEED-01): it is frozen history, not maintained, and no merge requirement.

## Development

```bash
git clone https://github.com/carbonphysicsai/Carbon.git
cd Carbon
# Use the committed Carbon Dev Container / canonical Ubuntu environment.
./scripts/dev/bootstrap.sh
./scripts/dev/doctor.sh
./scripts/dev/ci.sh
```

Follow [Development setup](docs/DEVELOPMENT.md) and the [environment guide](docs/development/ENVIRONMENT.md). Optional science and network dependencies have separate setup requirements. Contributors should read [AGENTS.md](AGENTS.md) before changing code or specifications.

For commercial enquiries and project updates, visit [carbonphysics.ai](https://carbonphysics.ai). Keep confidential customer data out of public issues.

## License

Carbon's subnet software, including everything a miner or validator needs to run, is licensed under the [MIT License](LICENSE). `brand/`, `Business/`, `website/` and `presentations/` are proprietary to Carbon Physics, Inc. and are not covered by it. The license does not extend to models or methods submitted to the subnet, or to its outputs. See [LICENSE](LICENSE) for the details.
