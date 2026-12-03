# Mainnet SN116 Cutover Guide: `mainnet-winner-v7` -> `mainnet-winner-v8` (`Prove 30 -> Drip 60 -> Graduate at 90` Miner Hold Bonus Stacked on Stage A Holder Loyalty)

> **Scope:** Offline policy registration, on-chain audit documentation, operator cutover, and rollback runbook only. Nothing in this repository mutates live state or submits weights without explicit live-ops execution under owner standing authorization.

## 1. Pinned Policy Digests (`carbon/rewards/weight_policies/registry.json`)

| Field | Previous (`mainnet-winner-v7`, Stage A Loyalty) | Target (`mainnet-winner-v8`, Stage A Loyalty + `lot_vest_v1`) |
| :--- | :--- | :--- |
| **Version** | `mainnet-winner-v7` | `mainnet-winner-v8` |
| **`policy_digest`** | `sha256:617031ac7f4afc8b81f96f30239e84c3539cc2e6b68eccabd58f2d67d05c463a` | `sha256:51e080688adb145684152ecdbd45ee474ebc955a89cbe4464483e4b1a17a8702` |
| **Authority** | `OWNER-WEIGHTS-AUTHORITY-01` | `OWNER-WEIGHTS-AUTHORITY-01` |
| **Network / Netuid** | `finney` / `116` (`burn_uid: 0`, `cadence_blocks: 360`) | `finney` / `116` (`burn_uid: 0`, `cadence_blocks: 360`) |
| **Route** | `WATERFALL_KING_BONUS_TREASURY_LOYALTY_BURN` | `WATERFALL_KING_BONUS_TREASURY_LOYALTY_BURN` |
| **Slot Architecture** | `4 × 25%` (`total_slots: 4`, `route_empty_slots_to_overflow: true`) | `4 × 25%` (`total_slots: 4`, `route_empty_slots_to_overflow: true`) |
| **eTAO Anchor** | `challenge_pool_etao_anchor_bps: 4100` | `challenge_pool_etao_anchor_bps: 4100` |
| **Rung 1 King** | `electric-motor-magnetics` (`ee2348b1...`, `full_reset`, `enforce_king_u16_floor: true`) | `electric-motor-magnetics` (`ee2348b1...`, `full_reset`, `enforce_king_u16_floor: true`) |
| **Rung 2 Hold Mode** | `window_v1` (rolling `600`-epoch window, `0%` free sell) | `lot_vest_v1` (`Prove 30 -> Drip 60 -> Graduate at 90`, `20%` GPU allowance) |
| **Rung 3 Treasury** | `UID 498` & `UID 499` (`treasury_overflow_bps: 0`, cap `50,000 alpha`) | `UID 498` & `UID 499` (`treasury_overflow_bps: 0`, cap `50,000 alpha`) |
| **Rung 4 Holder Loyalty** | `UID 250` & `UID 251` (`100%` overflow, `0%` burn) | `UID 250` & `UID 251` (`100%` overflow, `0%` burn) |

## 2. `lot_vest_v1` Economic Rules & Inherited Stage A Routing (`mainnet-winner-v8`)

All Stage A `mainnet-winner-v7` routing (`4 × 25%` `total_slots: 4`, `route_empty_slots_to_overflow: true`, `challenge_pool_etao_anchor_bps: 4100`, `enforce_king_u16_floor: true`, `excluded_coldkeys` covering owner + `CarbonTreasuryVault` `5HVHGgWc1RvFFCkS678oB4DBjR8ZumAiAFsVXDf3aJCNbY8T` + `CarbonLoyaltyVault` `5GL7zk9X9896u8ybV3qUtsVRMhBtTUChKyUtNJYfzsnqeXYz`, `hold_cap_q12: 400000000000`, `treasury_overflow_bps: 0` with sinks `UID 498` & `UID 499`, `treasury_stake_cap_rao: 50000000000000`, and Rung 4 Loyalty sinks `UID 250` & `UID 251`) is preserved verbatim.

Rung 2 upgrades to `hold_mode = "lot_vest_v1"`:
1. **Proving Lock (`prove_lock_epochs = 600`, ~30 days):** Each epoch's Crown credit creates a dated `CrownLot(born_epoch = epoch)` that drips `0` bonus while `current_epoch - lot.born_epoch < 600`.
2. **Drip Window & Carry-Over (`drip_epochs = 1200`, ~60 days, `window_bonus_rate_bps = 5000` -> `+50%`):** Starting at age `600` epochs, each active lot drips `1 / 1200` of its current `lot_target_bonus_rao` per epoch, bounded by `unpaid_rao = max(0, lot_target_bonus_rao - lot_paid_bonus_rao)`. Only settled `bonus_credit.v1` receipts (allocated deterministically oldest-lot-first) increment `lot_paid_bonus_rao`; unpaid balance from throttled epochs carries smoothly past `born_epoch + 1800` until fully paid, then stops dead at `0`.
3. **20% Penalty-Free GPU Cost Allowance (`free_sell_bps = 2000`, `zero_bonus_sold_bps = 5000`):**
   - `worst_sold_ratio <= 0.20`: rate multiplier `= 1` (full `+50%` on retained lot principal).
   - `0.20 < worst_sold_ratio < 0.50`: linear taper multiplier `= (0.50 - S) / 0.30`.
   - `worst_sold_ratio >= 0.50`: multiplier `= 0` (Reign permanently latches forfeited; no clawback of prior paid drips).
4. **Crown Reign Grouping (`reign_gap_epochs = 40`, ~48h):** Consecutive/overlapping Crown wins join an open Reign while not forfeited, not finished/graduated, and within `40` epochs of the last Crown credit, unifying multi-day halving emissions and simultaneous multi-Challenge wins under one `20%` GPU allowance while isolating new future Reigns from old forfeited/graduated ones.
5. **Chronological LIFO + Option A Bonus Harvest:** Sells deduct from `harvestable_bonus_rao` first, then strictly LIFO across `(CrownLot, ExternalLot)` entries — protecting post-Crown validator staking yield and blocking pre-Crown whale masking, same-epoch buy masking, and sell-then-buyback wash attacks.
6. **Zero New Schema Mutation & Automatic `v4`/`v7` Backfill Reconciliation:** Uses existing `hold_bonus_ledger.jsonl` records unchanged, while `backfill_clamp_ep` safely reconciles any first-waterfall lump-sum settlement of pre-`26659` `v4` intents without triggering phantom LIFO sells on clean-hold Opening Lots.

## 3. On-Chain Archive & Live Telemetry Verification (`UID 354`, Loyalty Vault, Treasury Vault)

Verified read-only against Finney archive (`wss://archive.chain.opentensor.ai:443`) and Finney finalized head (`wss://entrypoint-finney.opentensor.ai:443`, `chain_getFinalizedHead` block `9642001`, `block_hash: 0x05d61368f84e53e273f2737cf3b030e16488eaffdf474367d3135590bc4703b0`, epoch `26783`, `last_epoch_block: 9641796`, `miner_etao_bps: 4100`, `epoch_miner_emission_rao: 147600823680`):

- **`UID 354` Coldkey:** `5GNT77U8rC81CAzJu6r2FzkwYHiBFEAtiBnVdSE6WAejoGCd`
- **`UID 354` Active `SN116` Hotkey:** `5HKf8RVX7tzCZGf4vmpSFpmetFNxaRcdd3R36rN6UjQ3CLjx` (`BlockAtRegistration = 9579291`; all 7 other coldkey-owned hotkeys hold `0` `SN116` stake)
- **First Motor Crown Win:** Epoch `26623` (block `9584280`, `last_epoch_block = 9584196`, `em354 = 147,600,823,680` rao)
- **Historical `360`-Block Unstake Epochs:** `26626`, `26636`, `26640`, `26647`, `26649`, `26653`, `26656`, and **`26658`** (`blk = 9596880`, following final on-chain unstake between blocks `9596591` and `9596592` in epoch `26657`)
- **`clean_hold_start_epoch`:** **`26659`** (block `9597240`) — continuous strictly rising `0`-sell hold through block `9642001` (`epoch = 26783`: `124` epochs credited since `26659`; unlocks at `epoch = 27259`)
- **`initial_crown_rao` (`ep = 26659`):** **`147613555174`** rao (`147.613555174 alpha`)
- **Live Finalized Stakes (`blk = 9642001`, `ep = 26783`):**
  - `UID 354` (`5GNT77U8...`): `2,787,085,643,292` rao (`~2,787.09 alpha`, zero sells)
  - `CarbonLoyaltyVault` (`5GL7zk9X...`, `UID 250` & `UID 251`): `2,943,120,169,981` rao (`~2,943.12 alpha`)
  - `CarbonTreasuryVault` (`5HVHGgWc...`, `UID 498` & `UID 499`): `12,474,484,465,253` rao (`~12,474.48 alpha`)

## 4. Safe Operator Cutover (`mainnet-winner-v7` -> `mainnet-winner-v8`)

1. **Pull Branch & Settle Pending Commit-Reveal:**
   - Pull `feat/waterfall-v8-hold-bonus` (once merged) on `OWNER-WEIGHTS-AUTHORITY-01`.
   - Allow `settle_pending` to clear any open `mainnet-winner-v7` `REVEAL_PENDING` dispatch before switching `policy_digest`.
2. **Update `standing.json` (`chmod 0600`, non-symlink):**
   - Set `"policy_digest": "sha256:51e080688adb145684152ecdbd45ee474ebc955a89cbe4464483e4b1a17a8702"`.
3. **Switch Policy Flag / Profile:**
   - Update `--policy-version mainnet-winner-v8`, keeping existing `--journal`, `--ledger`, and `--hold-ledger` paths completely intact. Do NOT edit or reset `hold_bonus_ledger.jsonl`.
4. **Dry-Run Preview First (Read-Only, No Wallet):**
   ```bash
   python -m carbon.validator_setup weights preview \
     --config <operator-weights.json> \
     --standing <standing.json> \
     --journal <publication.sqlite3> \
     --ledger <winners.jsonl> \
     --lean-pool electric-motor-magnetics=<motor-pool.sqlite3> \
     --policy-version mainnet-winner-v8
   ```
   Confirm `"signed": false`, `"policy": "mainnet-winner-v8"`, `"route": "WATERFALL_KING_BONUS_TREASURY_LOYALTY_BURN"`, `sum(winners) + sum(hold_bonus) + sum(treasury) + sum(loyalty) + burn == 1000000000000`, and zero mutation of `hold_bonus_ledger.jsonl`.
5. **Activate Under Receipted Owner Go:** Resume `weights run` for the next `360`-block `SN116` epoch.

## 5. Emergency Rollback (`mainnet-winner-v8` -> `mainnet-winner-v7`)

1. **Clear Pending Dispatch:** Allow `settle_pending` (or `reconcile_during_pause`) to clear any open reveal.
2. **Revert `standing.json` & `--policy-version` to `mainnet-winner-v7`:**
   - Set `"policy_digest": "sha256:617031ac7f4afc8b81f96f30239e84c3539cc2e6b68eccabd58f2d67d05c463a"` and `--policy-version mainnet-winner-v7` (keeping existing `hold_bonus_ledger.jsonl`, `winners.jsonl`, and `publication.sqlite3` intact).
3. **Verify via `weights preview`:** Confirm `"policy": "mainnet-winner-v7"` replays seamlessly over the untouched `hold_bonus_ledger.jsonl`.
