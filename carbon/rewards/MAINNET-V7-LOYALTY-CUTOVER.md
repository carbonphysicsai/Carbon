# Mainnet SN116 Stage A Cutover Guide: `mainnet-winner-v6` -> `mainnet-winner-v7` (Rung 4 Holder Loyalty Vault & Zero-Burn `4 × 25%` Waterfall)

> **Scope:** Stage A activates on-chain Rung 4 emission routing into the deployed `CarbonLoyaltyVault` (`0xa55494D4dB43f6280F181cB5e5872D4eb2dA26A8`) so the Loyalty Pool compounds immediately in the background with `0%` burn, **while keeping the 30-day Ignition Pool countdown (`campaignStartBlock`) on hold until Stage B public launch**.

## 1. Pinned Policy Digests (`carbon/rewards/weight_policies/registry.json`)

| Field | Previous (`mainnet-winner-v6`, Stage 5C) | Stage A Target (`mainnet-winner-v7`, Rung 4 Loyalty) |
| :--- | :--- | :--- |
| **Version** | `mainnet-winner-v6` | `mainnet-winner-v7` |
| **`policy_digest`** | `sha256:e98a48db7be3be36136ed6ae3e9fe862695a1b8b3bb76efdce90c6411811592f` | `sha256:617031ac7f4afc8b81f96f30239e84c3539cc2e6b68eccabd58f2d67d05c463a` |
| **Authority** | `OWNER-WEIGHTS-AUTHORITY-01` | `OWNER-WEIGHTS-AUTHORITY-01` |
| **Network / Netuid** | `finney` / `116` (`burn_uid: 0`, `cadence_blocks: 360`) | `finney` / `116` (`burn_uid: 0`, `cadence_blocks: 360`) |
| **Route** | `WATERFALL_KING_BONUS_TREASURY_BURN` | `WATERFALL_KING_BONUS_TREASURY_LOYALTY_BURN` |
| **Slot Architecture** | `1 × 100%` (`electric-motor-magnetics`) | `4 × 25%` (`total_slots: 4`, `route_empty_slots_to_overflow: true`) |
| **eTAO Anchor** | None | `challenge_pool_etao_anchor_bps: 4100` (`+9%` Jan 3 shift -> `100%` Loyalty) |
| **Rung 3 Council Treasury** | `100%` of post-bonus decay up to `50,000 α`, excess burned | `0%` during launch pre-fill (`treasury_overflow_bps: 0`; `~11.75k α` parked, sinks retained) |
| **Rung 4 Holder Loyalty** | Disabled | `100%` of post-bonus Overflow (`UID 250` & `UID 251`, `0%` burn) |

## 2. Live Deployed Finney (`964`) / `SN116` Loyalty Vault & Sink Pins (Verified Finalized)

- **`CarbonLoyaltyVault` (`964`):** `0xa55494D4dB43f6280F181cB5e5872D4eb2dA26A8` (block `9632835`, tx `0xc76457e0babaac76bda4210d033123c01d60df9012d44eee9720bbfce193cdf8`)
- **Vault Coldkey (`SS58` / `0x080C`):** `5GL7zk9X9896u8ybV3qUtsVRMhBtTUChKyUtNJYfzsnqeXYz` (`0xbcb2dff34a6bbb526d6037307bf37253ea14538ec5b20452acdc97e7e19e8655`)
- **Vault Parking Hotkey (`UID`-less):** `5G1kKmyK8LALwqVTSHzQNQBzYtTXjfXwF48ZYZk5v2YZvKuo` (`0xaeaf80e5ae1f93ac0efd8dcec1392858b697df10a681c6d4ae2f35ed88acb24f`)
- **Loyalty Sink 0 (`UID 250`):**
  - `hotkey`: `5E5xnxik8hQE18WS75V8V4Mc2bu8pUGwSq1YekXVwpeBMcfW` (`0x596dfddc60367931333e100f84149a466018f18997569d9ccf2f1f969055e45e`)
  - `coldkey`: `5GL7zk9X9896u8ybV3qUtsVRMhBtTUChKyUtNJYfzsnqeXYz`
  - `registered_at` (`BlockAtRegistration`): `9632836` (tx `0xb6b046c736385fd764fec0a8ecb1d19f1307763ead5225c0b0ea17ede9d42d98`)
- **Loyalty Sink 1 (`UID 251`):**
  - `hotkey`: `5H3zAmQY7ZKCr32Tvm6fskK4VWQ3MLspJXj31rjFHZ9oDkX8` (`0xdca0d5426fdbdc490aa9358b92be3946371f8c84948efc8757f87185cb614000`)
  - `coldkey`: `5GL7zk9X9896u8ybV3qUtsVRMhBtTUChKyUtNJYfzsnqeXYz`
  - `registered_at` (`BlockAtRegistration`): `9632837` (tx `0x63032d4731e0172d767eeb60189419e2e19015192a94a66081c4ccd6347167d1`)
- **2-of-3 Guardians:** `0x28661438F10fD32d54AE7644accB132dB110E732`, `0xb30212bF00C04D3a66492808C0c0fA56D77Ff0e2`, `0x75De771154Dc864234b9DFF568b969FFCC3feE33`
- **Keeper (`park` & Merkle Epoch Queue):** `0x898a677a0498238CFCf175EC6de2a269bE7e2C2e` (30-min automated `park-keeper` already active on `CarbonTreasuryVault` + `CarbonLoyaltyVault`)

## 3. Safe Operator Cutover (`mainnet-winner-v6` -> `mainnet-winner-v7`)

1. **Pull Branch & Settle Pending Commit-Reveal:**
   - Pull `feat/waterfall-v7-loyalty` on the weight publisher host (`OWNER-WEIGHTS-AUTHORITY-01`).
   - Allow `settle_pending` to clear any open `mainnet-winner-v6` `REVEAL_PENDING` dispatch before switching `policy_digest` in the same epoch.
2. **Update `standing.json` (`chmod 0600`, non-symlink):**
   - Set `"policy_digest": "sha256:617031ac7f4afc8b81f96f30239e84c3539cc2e6b68eccabd58f2d67d05c463a"`.
   - Keep `authority` (`OWNER-WEIGHTS-AUTHORITY-01`), `authority_record`, `publisher_hotkey`, `expected_runtime_spec`, and block window aligned with live `SN116`.
3. **Switch Policy Flag / Profile:**
   - Update `--policy-version mainnet-winner-v7` (or operator unit config `"policy_version": "mainnet-winner-v7"`), keeping existing `--journal`, `--ledger`, and `--hold-ledger` paths unchanged.
4. **Dry-Run Preview First (Read-Only, No Wallet):**
   ```bash
   python -m carbon.validator_setup weights preview \
     --config <operator-weights.json> \
     --standing <standing.json> \
     --journal <publication.sqlite3> \
     --ledger <winners.jsonl> \
     --lean-pool electric-motor-magnetics=<motor-pool.sqlite3> \
     --policy-version mainnet-winner-v7
   ```
   Confirm:
   - `"signed": false` and `"policy": "mainnet-winner-v7"`
   - `"route": "WATERFALL_KING_BONUS_TREASURY_LOYALTY_BURN"`
   - `targets["treasury"] == []` (`treasury_overflow_bps == 0`) and `targets["loyalty"]` resolves `UID 250` & `UID 251` (`100%` of post-bonus overflow)
   - `burn == 0` (`sum(winners) + sum(hold_bonus) + sum(treasury) + sum(loyalty) + burn == 1000000000000`)
   - `hold_bonus_ledger.jsonl` is unmodified by `preview`.
5. **Activate Under Owner Go:** Enable/run `weights run` for the next `360`-block `SN116` epoch.

## 4. Stage B (Deferred Until Public Launch Announcement)

- Keep `loyalty-keeper.mjs` **off** during Stage A pre-fill so `100%` of incoming Rung-4 Alpha accumulates untouched on `CarbonLoyaltyVault.parkingHotkey` (`5G1kKmyK8LALwqVTSHzQNQBzYtTXjfXwF48ZYZk5v2YZvKuo`).
- On public launch day, pin `campaignStartBlock = <finalized_finney_launch_block>` in the loyalty keeper config so the full **30-day (`216,000`-block) Ignition Pool entry window** starts at public launch.

## 5. Emergency Rollback (`mainnet-winner-v7` -> `mainnet-winner-v6`)

1. Allow any open `REVEAL_PENDING` commit to settle cleanly.
2. Revert `standing.json` `"policy_digest"` to `"sha256:e98a48db7be3be36136ed6ae3e9fe862695a1b8b3bb76efdce90c6411811592f"` and `--policy-version mainnet-winner-v6` (preserving existing `publication.sqlite3`, `winners.jsonl`, and `hold_bonus_ledger.jsonl`).
3. Verify via `weights preview` before resuming `weights run`.
