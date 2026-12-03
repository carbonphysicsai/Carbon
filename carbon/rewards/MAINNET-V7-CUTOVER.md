# Mainnet SN116 Cutover Guide: `mainnet-winner-v6` -> `mainnet-winner-v7` (`Prove 30 -> Drip 60 -> Graduate at 90` Miner Hold Bonus)

> **Scope:** Offline policy registration, on-chain audit documentation, operator cutover, and rollback runbook only. Nothing in this repository mutates live state or submits weights without explicit live-ops execution under owner standing authorization.

## 1. Pinned Policy Digests (`carbon/rewards/weight_policies/registry.json`)

| Field | Previous (`mainnet-winner-v6`) | Target (`mainnet-winner-v7`) |
| :--- | :--- | :--- |
| **Version** | `mainnet-winner-v6` | `mainnet-winner-v7` |
| **`policy_digest`** | `sha256:e98a48db7be3be36136ed6ae3e9fe862695a1b8b3bb76efdce90c6411811592f` | `sha256:7496653bd034371f1ed247eb3f4ef2938b6276d0f899c3d855c81e37240421cb` |
| **Authority** | `OWNER-WEIGHTS-AUTHORITY-01` | `OWNER-WEIGHTS-AUTHORITY-01` |
| **Network / Netuid** | `finney` / `116` (`burn_uid: 0`, `cadence_blocks: 360`) | `finney` / `116` (`burn_uid: 0`, `cadence_blocks: 360`) |
| **Route** | `WATERFALL_KING_BONUS_TREASURY_BURN` | `WATERFALL_KING_BONUS_TREASURY_BURN` |
| **Challenges** | `["electric-motor-magnetics"]` (pack `ee2348b1...`, `full_reset`) | `["electric-motor-magnetics"]` (pack `ee2348b1...`, `full_reset`) |
| **Rung 2 Hold Mode** | `window_v1` (rolling `600`-epoch window, `0%` free sell) | `lot_vest_v1` (`Prove 30 -> Drip 60 -> Graduate at 90`, `20%` GPU allowance) |
| **Rung 3 Treasury** | Active (`UID 498` & `UID 499`, `treasury_stake_cap_rao: 50000000000000`) | Active (`UID 498` & `UID 499`, `treasury_stake_cap_rao: 50000000000000`) |

## 2. `lot_vest_v1` Economic Rules (`mainnet-winner-v7`)

All unchanged Rung 1 (`100%` day 1, halving every 24h, `enforce_king_u16_floor = false`), empty/excluded slot `UID 0` burn, `excluded_coldkeys`, `hold_cap_q12 = 400000000000` (`40%`), Rung 3 Treasury (`UID 498` / `UID 499` up to `50,000 alpha`), and Rung 4 `UID 0` burn rules inherit verbatim from `mainnet-winner-v6`.

Rung 2 upgrades to `hold_mode = "lot_vest_v1"`:
1. **Proving Lock (`prove_lock_epochs = 600`, ~30 days):** Each epoch's Crown credit creates a dated `CrownLot(born_epoch = epoch)` that drips `0` bonus while `current_epoch - lot.born_epoch < 600`.
2. **Drip Window & Carry-Over (`drip_epochs = 1200`, ~60 days, `window_bonus_rate_bps = 5000` -> `+50%`):** Starting at age `600` epochs, each active lot drips `1 / 1200` of its current `lot_target_bonus_rao` per epoch, bounded by `unpaid_rao = max(0, lot_target_bonus_rao - lot_paid_bonus_rao)`. Only actual settled `bonus_credit.v1` receipts (allocated deterministically oldest-lot-first) increment `lot_paid_bonus_rao`; unpaid balance from throttled epochs carries smoothly past `born_epoch + 1800` until fully paid, then stops dead at `0`.
3. **20% Penalty-Free GPU Cost Allowance (`free_sell_bps = 2000`, `zero_bonus_sold_bps = 5000`):**
   - `worst_sold_ratio <= 0.20`: rate multiplier `= 1` (full `+50%` on retained lot principal).
   - `0.20 < worst_sold_ratio < 0.50`: linear taper multiplier `= (0.50 - S) / 0.30`.
   - `worst_sold_ratio >= 0.50`: multiplier `= 0` (Reign permanently latches forfeited; no clawback of prior paid drips).
4. **Crown Reign Grouping (`reign_gap_epochs = 40`, ~48h):** Consecutive/overlapping Crown wins join an open Reign while not forfeited, not finished/graduated, and within `40` epochs of the last Crown credit, unifying multi-day halving emissions and simultaneous multi-Challenge wins under one `20%` GPU allowance while isolating new future Reigns from old forfeited/graduated ones.
5. **Chronological LIFO + Option A Bonus Harvest:** Sells deduct from `harvestable_bonus_rao` first, then strictly LIFO across `(CrownLot, ExternalLot)` entries — protecting post-Crown validator staking yield and blocking pre-Crown whale masking, same-epoch buy masking, and sell-then-buyback wash attacks.
6. **Zero JSONL Schema Mutation:** Uses the exact 5 existing `hold_bonus_ledger.jsonl` record kinds (`crown_credit.v1`, `bonus_credit.v1`, `stake_sample.v1`, `epoch_emission.v1`, `settled_intent.v1`).

## 3. On-Chain Archive Verification of `UID 354` (`5GNT77U8...`)

Verified read-only against Finney archive (`wss://archive.chain.opentensor.ai:443`) and Finney finalized head (`wss://entrypoint-finney.opentensor.ai:443`, `chain_getFinalizedHead` block `9641649`, epoch `26782`, `2026-12-03T13:19:24Z`):

- **Coldkey:** `5GNT77U8rC81CAzJu6r2FzkwYHiBFEAtiBnVdSE6WAejoGCd`
- **Active `SN116` Hotkey (`UID 354`):** `5HKf8RVX7tzCZGf4vmpSFpmetFNxaRcdd3R36rN6UjQ3CLjx` (`BlockAtRegistration = 9579291`; all 7 other coldkey-owned hotkeys hold `0` `SN116` stake)
- **First Motor Crown Win:** Epoch `26623` (block `9584280`, `last_epoch_block = 9584196`, `em354 = 147,600,823,680` rao, `incentive[354] = 65535`)
- **Cumulative Verified Crown Alpha Earned (`26623..26782`):** `6,312,490,691,632` rao (`6,312.490691632 alpha`)
- **Historical `360`-Block Unstake Epochs:** `26626`, `26636`, `26640`, `26647`, `26649`, `26653`, `26656`, and **`26658`** (`blk = 9596880`, where snapshot stake fell `147,613,553,855 -> 73,800,411,840` after an on-chain unstake between blocks `9596591` and `9596592` in epoch `26657` prior to the `9596796` coinbase mint)
- **`clean_hold_start_epoch`:** **`26659`** (block `9597240`, `ts_ms = 1795770948000`) — first `360`-block epoch after `last_sell_epoch = 26658` with strictly increasing, continuous `0`-sell hold through `ep = 26782` (`123` epochs / `6.15` days credited as of `ep = 26782`; unlocks at `ep = 27259` = `477` epochs / `23.85` days remaining)
- **`clean_hold_start_staked_rao` (`ep = 26659`):** `147,613,555,174` rao (`147.613555174 alpha`)
- **`current_staked_rao` (`blk = 9641649`, `ep = 26782`):** `2,786,337,019,015` rao (`2,786.337019015 alpha`)
- **`initial_crown_rao`:** `min(147_613_555_174, 2_786_337_019_015, 6_312_490_691_632) = 147613555174` rao (with all post-`26659` `hold_bonus_ledger.jsonl` Crown credits and stake samples replaying cleanly on top of this Opening Lot)

## 4. Safe Operator Cutover (`v6 -> v7`)

1. **Settle Pending Commit-Reveal First:** Allow `settle_pending` to clear any open `mainnet-winner-v6` `REVEAL_PENDING` dispatch before switching `policy_digest`.
2. **Update `standing.json` (`chmod 0600`, non-symlink):**
   - Set `"policy_digest": "sha256:7496653bd034371f1ed247eb3f4ef2938b6276d0f899c3d855c81e37240421cb"`.
3. **Switch Policy Flag / Profile:** Set `--policy-version mainnet-winner-v7` (keeping `--journal`, `--ledger`, and `--hold-ledger` paths unchanged — do NOT edit or reset `hold_bonus_ledger.jsonl`).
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
   Confirm `"signed": false`, `"policy": "mainnet-winner-v7"`, `sum(winners) + sum(hold_bonus) + sum(treasury) + burn == 1000000000000`, and `hold_bonus_ledger.jsonl` is unmodified.
5. **Activate Under Receipted Owner Go:** Enable/run `weights run` for the next `360`-block `SN116` epoch.

## 5. Emergency Rollback (`v7 -> v6`)

1. **Clear Pending Dispatch:** Wait for `settle_pending` (or `reconcile_during_pause`) to clear any pending reveal.
2. **Revert `standing.json` & `--policy-version` to `mainnet-winner-v6`:**
   - Set `"policy_digest": "sha256:e98a48db7be3be36136ed6ae3e9fe862695a1b8b3bb76efdce90c6411811592f"` and `--policy-version mainnet-winner-v6` (keeping existing `hold_bonus_ledger.jsonl`, `winners.jsonl`, and `publication.sqlite3` intact).
3. **Verify via `weights preview`:** Confirm `"policy": "mainnet-winner-v6"` replays seamlessly over the untouched `hold_bonus_ledger.jsonl`.
