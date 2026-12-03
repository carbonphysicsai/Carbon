# Carbon Subnet 116: Protocol Vaults, Emission Routing, and Non-Custodial Verification

This document is the public on-chain registry and security specification for all non-miner emission destinations on **Bittensor Subnet 116 (Carbon, Finney Chain ID `964`)**.

**Core guarantee:** Neither the **Carbon Community Treasury Vault** (`UID 498`, `UID 499`) nor the **Carbon Loyalty Vault** (`UID 250`, `UID 251`) is a team wallet or EOA. Both vaults are **immutable, non-upgradeable Finney EVM smart contracts** whose Substrate coldkeys are mathematically **keyless** (`blake2b_256("evm:" || contract_address)`). No private key exists for either vault coldkey or any of their sink/parking hotkeys, and neither contract contains a team `withdraw()`, `sweepToOwner()`, proxy upgrade, or `selfdestruct()` path.

Full verbatim Solidity source code matching live Finney bytecode 100% byte-for-byte is published in [`contracts/vaults/src/`](../contracts/vaults/src/).

---

## 1. Complete SN116 Non-Miner Emission Destination Registry

Every non-miner UID receiving validator weights on Subnet 116 falls into one of three categories:

| Role | SN116 UID(s) | Destination Coldkey (SS58) | Keyless? | Governing Contract (Finney `964`) | Purpose |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Burn** | `UID 0` | Subnet 116 Burn UID | N/A (Protocol burn) | Subtensor Runtime | Permanent emission burn when all higher waterfall rungs are satisfied or capped |
| **Carbon Community Treasury Vault** | `UID 498`, `UID 499` | `5HVHGgWc1RvFFCkS678oB4DBjR8ZumAiAFsVXDf3aJCNbY8T` | **Yes** (`blake2b("evm:" \|\| 0xA1347f...)`) | [`CarbonTreasuryVault`](../contracts/vaults/src/CarbonTreasuryVault.sol) (`0xA1347f50E6b8942Ff08E7725a10500eBC3c7F945`) controlled solely by [`CarbonCouncil`](../contracts/vaults/src/CarbonCouncil.sol) (`0x9FE8274Af58DB23FC7c699A8d41C28Deb94BA46b`) | Community-governed ecosystem treasury (`50,000 α` hard routing cap); funds move only via token-holder governance vote + 48-hour timelock |
| **Carbon Loyalty Vault** | `UID 250`, `UID 251` | `5GL7zk9X9896u8ybV3qUtsVRMhBtTUChKyUtNJYfzsnqeXYz` | **Yes** (`blake2b("evm:" \|\| 0xa55494...)`) | [`CarbonLoyaltyVault`](../contracts/vaults/src/CarbonLoyaltyVault.sol) (`0xa55494D4dB43f6280F181cB5e5872D4eb2dA26A8`) | Non-custodial on-chain distribution vault for long-term SN116 Alpha holders; funds move only via timelocked, drip-capped Merkle proofs |

### Subnet Owner Exclusion

- **Subnet 116 Owner Coldkey:** `5D5RwyMPFaKLwChEcfb5yPA6VENHxJBagcHkP5aztfg8Ynj9` (`0x2cc9ed0651aeddaf87489750dd528eac6f07e4bef9fee74ad5f1e970630a831c`)
- The Subnet Owner coldkey is **explicitly excluded** from:
  1. Miner Challenge King payouts (Rung 1) and Miner Hold Bonus payouts (Rung 2) in the validator settlement policy.
  2. All `CarbonCouncil` / `CarbonTreasuryVault` payouts (`carbonPayoutRule = 1` permanently rejects transfers to `excludedColdkeys`, initialized with the Subnet Owner coldkey at deployment).
  3. All `CarbonLoyaltyVault` holder distribution Merkle roots.

### How SN116 Emission Routing Works (4-Rung Waterfall)

Validator weight assignment on Subnet 116 follows an ordered deterministic waterfall:

1. **Rung 1 (Active Challenge Kings):** Active winning miners on live physics challenges receive their epoch share according to the pinned challenge weight policy (starting at 100% of their slot share upon beating the standing record and decaying on a fixed schedule when no new improvement arrives).
2. **Rung 2 (Miner Hold Bonus):** Qualifying winning miners who retain earned Alpha receive a bounded retention bonus from post-Rung-1 decay.
3. **Rung 3 (Carbon Community Treasury Vault, `UID 498` / `UID 499`):** Overflow emissions can route to the keyless Community Treasury Vault up to its configured stake cap (`50,000 α`), split across identity-pinned `(hotkey, coldkey, registered_at)` sink UIDs for deregistration resilience.
4. **Rung 4 (Carbon Loyalty Vault, `UID 250` / `UID 251`):** Post-miner overflow emissions route to the keyless Carbon Loyalty Vault (`UID 250` and `UID 251`, identity-pinned by `(hotkey, coldkey, registered_at)`), accumulating Alpha on-chain for non-custodial SN116 holder loyalty distributions. (Full distribution program rules and launch schedule will be announced publicly prior to epoch 1 root activation.)
5. **Fallback Burn (`UID 0`):** Any unrouted weight, capped residual, or sink-pin mismatch defaults directly to `UID 0` burn.

All emissions received by either vault's sink UIDs are permissionlessly swept (`park(index)`) to each vault's UID-less `parkingHotkey` under the same keyless vault coldkey. Because the parking hotkey has no UID, vault Alpha never acquires a validator permit, never votes in Yuma Consensus, and never dilutes validator dividends.

---

## 2. Why Neither Vault Can Be Drained by the Team

### A. Mathematical Proof of Keylessness (Zero Private Key Exists)

On Bittensor Subtensor EVM (Chain ID `964`), every EVM contract address `H160` maps deterministically via precompile `0x000000000000000000000000000000000000080C` (`AddressMapping`) to a 32-byte Substrate AccountId:

```text
vault_coldkey = blake2b_256(b"evm:" || contract_address_20_bytes)
```

Because `blake2b_256` is preimage-resistant, **no Sr25519 or Ed25519 private key exists** for `5HVHGgWc1RvFFCkS678oB4DBjR8ZumAiAFsVXDf3aJCNbY8T` or `5GL7zk9X9896u8ybV3qUtsVRMhBtTUChKyUtNJYfzsnqeXYz`. Neither Carbon nor any individual can sign a Substrate `transfer_stake`, `remove_stake`, or `balances.transfer` extrinsic from either coldkey.

Likewise, all sink hotkeys (`UID 498`, `UID 499`, `UID 250`, `UID 251`) and both parking hotkeys are derived inside the contract constructors via `keccak256(abi.encode(tag, chainid, address(this), index))` and bound directly to the vault coldkey via `INeuron.tryAssociateHotkey`. No private keys exist for any of these hotkeys either.

The **only** way a single rao of Alpha can leave either coldkey is through the deployed, immutable EVM bytecode of that vault contract executing a Subtensor `IStakingV2` (`0x0805`) precompile call under the contract's hard-coded rules.

### B. Carbon Community Treasury Vault (`0xA1347f50E6b8942Ff08E7725a10500eBC3c7F945`)

Deployed alongside `CarbonCouncil` (`0x9FE8274Af58DB23FC7c699A8d41C28Deb94BA46b`) at Finney block `9,597,255`:

| Security Invariant | On-Chain Enforcement (`CarbonTreasuryVault.sol` + `CarbonCouncil.sol`) |
| :--- | :--- |
| **Immutable & non-upgradeable** | Deployed directly (no proxy, no `delegatecall`, no `selfdestruct`). |
| **No EOA admin on the vault** | Inherits OpenZeppelin `TimelockController` with `admin = address(0)`. Only the vault itself holds `DEFAULT_ADMIN_ROLE`. |
| **Sole controller is `CarbonCouncil`** | `PROPOSER_ROLE`, `CANCELLER_ROLE`, and `EXECUTOR_ROLE` are granted exclusively to `CarbonCouncil` (`0x9FE8274A...`). Open execution (`address(0)`) is disabled (`false`). |
| **No arbitrary stake movement** | `STAKE_ADMIN` / arbitrary `moveStake` is removed. Public `park(index)` can move stake only from a vault sink hotkey to the vault's own `parkingHotkey` (same coldkey, same subnet `116`, no swap). |
| **Team cannot pay itself (`carbonPayoutRule = 1`)** | `CarbonCouncil` permanently reverts any `AlphaTransfer`, `AlphaUnstake`, or `TaoTransfer` proposal targeting an excluded coldkey, initialized with Subnet Owner `5D5Rwy...` and the vault coldkey. |
| **Team cannot outvote holders (`teamRule = 4`)** | Contributor seats are hard-capped at `<= 30%` of effective vote weight (`teamMaxShareBps = 3000`), while proposals require **`>= 60%` approval (`successBps = 6000`)**, **`>= 50%` quorum (`quorumBps = 5000`)**, and **non-zero holder votes** (`>= 1,000 α` held per holder seat, `minSeatAge = 7,200` blocks / ~24h). |
| **Hard weekly spending caps** | Maximum **`5,000 α` per 7 days** (`alphaCap = 5e12 rao`) and **`50 TAO` per 7 days** (`taoCap = 5e10 rao`), enforced on-chain before execution. |
| **5-day vote + 48-hour timelock + Guardian veto** | Proposals run for `36,000` blocks (~5 days), then queue in `CarbonTreasuryVault` for `172,800s` (48 hours) before execution. An independent Guardian (`0xb302...`, `guardianRule = 2`) may cancel malicious proposals during the delay but can **never** initiate or redirect payouts. |

### C. Carbon Loyalty Vault (`0xa55494D4dB43f6280F181cB5e5872D4eb2dA26A8`)

Deployed at Finney block `9,632,835`:

| Security Invariant | On-Chain Enforcement (`CarbonLoyaltyVault.sol`) |
| :--- | :--- |
| **100% non-custodial holder principal** | Holders never deposit or transfer principal into the vault; all holder Alpha remains in holders' own Substrate wallets at all times. |
| **Immutable & zero team-drain functions** | No proxy, no upgradeability, no `selfdestruct()`, no `withdraw()`, no `sweepToOwner()`. Alpha leaves the vault exclusively via `pushPayouts`, `claimWithColdkeySig`, or `claimToParkingHotkey` against an activated Merkle root. |
| **Hard daily drip circuit breaker** | `maxDailyDripBps = 600` (**6.0% of free reservoir per epoch**) with an immutable contract ceiling `MAX_DRIP_CEILING_BPS = 1000` (10.0%). Even a fully compromised keeper key cannot drain the vault in a single transaction or day. |
| **18-hour public timelock + 22-hour cadence** | Every queued Merkle root must sit publicly on-chain for `ROOT_TIMELOCK_DELAY = 64,800s` (18 hours) before activation, and roots cannot activate faster than `MIN_ROOT_INTERVAL = 79,200s` (22 hours) apart. |
| **2-of-3 Guardian multisig veto and pause** | Three distinct guardian addresses (`0x2866...`, `0xb302...`, `0x75De...`, all enforced distinct from the `keeper` `0x898a...`) control emergency `PAUSE`, `VETO_PENDING_ROOT`, `ROTATE_KEEPER` (which automatically purges any pending root from the outgoing keeper), `UPDATE_MAX_DRIP_BPS`, and `REPLACE_GUARDIAN`. **Guardians have zero withdrawal or payout privileges.** |
| **Strict aggregate liability & epoch guards** | Every payout enforces `totalClaimedRao + delta <= activeCumulativeLiabilityRao` prior to calling `IStakingV2.transferStake`, and epochs advance strictly monotonically (`epoch == activeEpoch + 1`). |
| **Deterministic L1 replay & self-claim fallback** | Every Merkle root is computed deterministically from public Finney chain state so any third party can audit a queued root during its 18-hour timelock. Holders can also pull their own claim directly on-chain via `claimWithColdkeySig` (native Sr25519 / Ed25519 precompile verification). |

---

## 3. Exact Finney Mainnet (`964`) Deployment Manifest

### Carbon Community Treasury (`CarbonCouncil` + `CarbonTreasuryVault`)

- **Network / Subnet:** Bittensor Finney (`chainId = 964`), Subnet `116`
- **`CarbonCouncil` Address:** `0x9FE8274Af58DB23FC7c699A8d41C28Deb94BA46b`
  - Deploy Block / Tx: `9,597,255` / `0x38a1ec8a333fc48459e049e37692d071770cbab09ca45d187fb9d15ef66e44cc`
  - Live Bytecode Length / SHA-256: `24,221` bytes / `e31c2982d220103be980c85652bdff98e85d553db47b66aa925b38453bb3341d`
- **`CarbonTreasuryVault` Address:** `0xA1347f50E6b8942Ff08E7725a10500eBC3c7F945`
  - Live Bytecode Length / SHA-256: `7,261` bytes / `a2a2f2ae89bf7a4bd532d60ca41f0f6ca43a16554082f8cf29634e7862474f28`
- **Keyless Vault Coldkey (`0x080C`):** `5HVHGgWc1RvFFCkS678oB4DBjR8ZumAiAFsVXDf3aJCNbY8T` (`0xefeb89e154895fdab5ad3e04dbc451d18afd9dc0ba301bcc82ef22181663cc68`)
- **UID-less Parking Hotkey:** `5DyyTgjF3W2xaiUHPJcnMs6P3nze4TtmqSb1iVFY2KnjeQTP` (`0x54dcc44a83df1529590e6850f3ea70b09782a1a687d016e066b5902f62c27334`)
- **Sink 0 (`UID 498`):** `5EJntfeBXpuJB8Jgss89uFyp468Z3xuBRLppgMPf42EwbgoJ` (`0x6336d99cb612977581e256ab46190f461be71c761d210c68dbf95034bbf4bb64`), registered at block `9,597,339` (tx `0x90c7013eb1dbe7bce11cbdc18bf807e45c624a43a9fd53e9efbaf12069bd903a`)
- **Sink 1 (`UID 499`):** `5CtoE4XJ9g9NHXY6Fb8DZy1uxGj5DdLPqkRksMMH5TqGVTwb` (`0x24adda4013380d6625c1c396e732ff305d5cae1a14df8ee6b354a1e5cc4abaa9`), registered at block `9,597,340` (tx `0x47b19866acd89da75d5a99e4ab7a7f6f559e22a2c5e21242b97d0a02804a0fb6`)
- **Governance Portal:** [council.carbonphysics.ai](https://council.carbonphysics.ai)

### Carbon Loyalty Vault (`CarbonLoyaltyVault`)

- **Network / Subnet:** Bittensor Finney (`chainId = 964`), Subnet `116`
- **`CarbonLoyaltyVault` Address:** `0xa55494D4dB43f6280F181cB5e5872D4eb2dA26A8`
  - Deploy Block / Tx: `9,632,835` / `0xc76457e0babaac76bda4210d033123c01d60df9012d44eee9720bbfce193cdf8`
  - Live Bytecode Length / SHA-256: `11,824` bytes / `33fe917dc86ef503768c43b39ff67ceb34418b70df87fce79c68d32f117f3865`
- **Keyless Vault Coldkey (`0x080C`):** `5GL7zk9X9896u8ybV3qUtsVRMhBtTUChKyUtNJYfzsnqeXYz` (`0xbcb2dff34a6bbb526d6037307bf37253ea14538ec5b20452acdc97e7e19e8655`)
- **UID-less Parking Hotkey:** `5G1kKmyK8LALwqVTSHzQNQBzYtTXjfXwF48ZYZk5v2YZvKuo` (`0xaeaf80e5ae1f93ac0efd8dcec1392858b697df10a681c6d4ae2f35ed88acb24f`)
- **Sink 0 (`UID 250`):** `5E5xnxik8hQE18WS75V8V4Mc2bu8pUGwSq1YekXVwpeBMcfW` (`0x596dfddc60367931333e100f84149a466018f18997569d9ccf2f1f969055e45e`), registered at block `9,632,836` (tx `0xb6b046c736385fd764fec0a8ecb1d19f1307763ead5225c0b0ea17ede9d42d98`)
- **Sink 1 (`UID 251`):** `5H3zAmQY7ZKCr32Tvm6fskK4VWQ3MLspJXj31rjFHZ9oDkX8` (`0xdca0d5426fdbdc490aa9358b92be3946371f8c84948efc8757f87185cb614000`), registered at block `9,632,837` (tx `0x63032d4731e0172d767eeb60189419e2e19015192a94a66081c4ccd6347167d1`)
- **On-Chain Guardrail Parameters:**
  - `maxDailyDripBps = 600` (6.0%/day; immutable ceiling `1000` / 10.0%)
  - `ROOT_TIMELOCK_DELAY = 64800` (18 hours)
  - `MIN_ROOT_INTERVAL = 79200` (22 hours)
  - `keeper`: `0x898a677a0498238CFCf175EC6de2a269bE7e2C2e`
  - `guardians[0..2]` (2-of-3): `0x28661438F10fD32d54AE7644accB132dB110E732`, `0xb30212bF00C04D3a66492808C0c0fA56D77Ff0e2`, `0x75De771154Dc864234b9DFF568b969FFCC3feE33`

---

## 4. Independent Verification (Zero-Trust Commands)

Anyone (including automated audit tooling) can independently verify every claim above in under one minute.

### Step 1: Verify Both Vault Coldkeys Are Mathematically Keyless (Zero Dependencies)

```bash
python3 - <<'PY'
import hashlib

ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"

def b58(b: bytes) -> str:
    n = int.from_bytes(b, "big")
    out = []
    while n:
        n, r = divmod(n, 58)
        out.append(ALPHABET[r])
    return "1" * (len(b) - len(b.lstrip(b"\x00"))) + "".join(reversed(out))

def evm_coldkey(addr: str) -> str:
    pub = hashlib.blake2b(b"evm:" + bytes.fromhex(addr.removeprefix("0x")), digest_size=32).digest()
    payload = b"\x2a" + pub
    chk = hashlib.blake2b(b"SS58PRE" + payload, digest_size=64).digest()[:2]
    return b58(payload + chk)

assert evm_coldkey("0xA1347f50E6b8942Ff08E7725a10500eBC3c7F945") == "5HVHGgWc1RvFFCkS678oB4DBjR8ZumAiAFsVXDf3aJCNbY8T"
assert evm_coldkey("0xa55494D4dB43f6280F181cB5e5872D4eb2dA26A8") == "5GL7zk9X9896u8ybV3qUtsVRMhBtTUChKyUtNJYfzsnqeXYz"
print("PASS: Both SN116 vault coldkeys are mathematically keyless EVM-mapped AccountIds.")
PY
```

### Step 2: Verify Live On-Chain Bytecode & Guardrails Against Published Solidity Source

Run the zero-dependency verifier against Finney RPC:

```bash
node contracts/vaults/verify-mainnet-bytecode.mjs
```

To also recompile the Solidity sources from scratch and confirm **100% byte-for-byte masked bytecode equality** against live Finney `964`, see [`contracts/vaults/README.md`](../contracts/vaults/README.md).
