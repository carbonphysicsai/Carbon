// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {ReentrancyGuard} from "@openzeppelin/contracts/utils/ReentrancyGuard.sol";
import {MerkleProof} from "@openzeppelin/contracts/utils/cryptography/MerkleProof.sol";
import {
    NEURON,
    ADDRESS_MAPPING,
    STAKING_V2,
    ED25519_VERIFY,
    SR25519_VERIFY,
    INeuron,
    IAddressMapping,
    IStakingV2,
    ISr25519Verify
} from "./Precompiles.sol";

/// @title CarbonLoyaltyVault
/// @notice Keyless Finney EVM settlement vault for Subnet 116 Rung-4 Holder Loyalty & Kickoff distributions.
/// @dev Design invariants (Post-Red-Team v2):
///  - Zero custody of user principal: users hold Alpha in their own Substrate coldkeys at all times.
///  - Keyless vault coldkey (`blake2b_256("evm:" ++ address)`): no private key exists for the vault's coldkey or hotkeys.
///  - Hard aggregate spending guard (`C01`/`CRIT-01`): `totalClaimedRao + delta <= activeCumulativeLiabilityRao`
///    enforced on every push and pull payout before any stake movement.
///  - Strict monotonic epoch sequence (`C02`/`CRIT-01`): `epoch == activeEpoch + 1` prevents terminal `uint64.max` lockups.
///  - Delegation griefing protection (`HIGH-02`/`L02`): `claimToParkingHotkey` is gated behind `KEEPER_GRACE_PERIOD`
///    (`3 days` after root activation) while `claimWithColdkeySig` (`sr25519` / `ed25519` `<Bytes>` challenge) is immediate.
///  - Built-in 2-of-3 guardian multisig controls emergency pause, epoch-bound pending-root veto, keeper rotation
///    (auto-purging any pending root from the outgoing keeper, `L01`), guardian replacement, and drip-cap tuning.
contract CarbonLoyaltyVault is ReentrancyGuard {
    uint16 public constant MAX_DRIP_CEILING_BPS = 1000; // Hard immutable 10.0%/day ceiling
    uint32 public constant MIN_TIMELOCK_DELAY = 1 hours;
    uint32 public constant MAX_TIMELOCK_DELAY = 7 days;
    uint32 public constant MIN_ALLOWED_INTERVAL = 12 hours;
    uint32 public constant KEEPER_GRACE_PERIOD = 3 days;
    uint32 public constant GUARDIAN_APPROVAL_TTL = 7 days;
    uint256 public constant MIN_ED_RESERVE_WEI = 1_000e9; // 1,000 rao (2x Subtensor 500 rao ED, LOW-04)
    uint256 public constant MAX_SHARE_ROUNDING_RAO = 1_000; // <= 0.000001 alpha U64F64 share conversion tolerance

    enum GuardianActionKind {
        PAUSE,
        UNPAUSE,
        VETO_PENDING_ROOT,
        ROTATE_KEEPER,
        UPDATE_MAX_DRIP_BPS,
        REPLACE_GUARDIAN
    }

    enum SkipReason {
        TRANSFER_FAILED,
        INVALID_PROOF
    }

    struct PendingRoot {
        uint64 epoch;
        uint64 executableAt;
        uint64 epochAllocationRao;
        uint64 cumulativeLiabilityRao;
        bytes32 merkleRoot;
        bool exists;
    }

    struct PayoutItem {
        bytes32 recipientColdkey;
        bytes32 targetValidatorHotkey;
        uint64 cumulativeEntitlementRao;
        bytes32[] proof;
    }

    error InvalidConfig();
    error NotKeeper();
    error NotGuardian();
    error NotSelf();
    error VaultPaused();
    error SinkIndexOutOfBounds();
    error SinkTaken(uint256 index);
    error ParkFailed();
    error NeuronRegistrationFailed();
    error RefundError();
    error LimitPriceOverflow();
    error InsufficientValueForBurn(uint256 burned, uint256 provided);
    error PendingRootAlreadyExists();
    error NoPendingRoot();
    error TimelockNotExpired(uint64 executableAt);
    error InvalidEpoch(uint64 provided, uint64 expected);
    error InvalidMerkleRoot();
    error LiabilityMismatch(uint64 expected, uint64 provided);
    error LiabilityCapExceeded(uint256 attemptedTotalClaimed, uint64 activeLiability);
    error InsufficientFreeReservoir(uint256 availableRao, uint256 requiredRao);
    error DripCapExceeded(uint256 requestedRao, uint256 maxAllowedRao);
    error KeeperGracePeriodActive(uint64 fallbackUnlockAt);
    error NothingToClaim();
    error InvalidMerkleProof();
    error BadSignature();
    error StakeMoveFailed();
    error StakeTransferFailed();

    event SinkRegistered(uint256 indexed index, bytes32 hotkey, address indexed payer, uint256 paid);
    event Parked(uint256 indexed index, uint256 amountRao);
    event ParkSkipped(uint256 indexed index);
    event EpochRootQueued(
        uint64 indexed epoch,
        bytes32 indexed merkleRoot,
        uint64 epochAllocationRao,
        uint64 cumulativeLiabilityRao,
        uint64 executableAt
    );
    event EpochRootActivated(
        uint64 indexed epoch, bytes32 indexed merkleRoot, uint64 cumulativeLiabilityRao
    );
    event PendingRootVetoed(uint64 indexed epoch, bytes32 indexed merkleRoot);
    event PayoutDelivered(
        bytes32 indexed recipientColdkey,
        bytes32 indexed validatorHotkey,
        uint64 entitledDeltaRao,
        uint64 deliveredRao,
        uint64 newCumulativeClaimedRao
    );
    event PayoutSkipped(
        bytes32 indexed recipientColdkey,
        bytes32 indexed validatorHotkey,
        uint64 deltaRao,
        SkipReason reason
    );
    event GuardianApproved(
        bytes32 indexed actionId, address indexed guardian, GuardianActionKind kind, uint256 approvalsCount
    );
    event GuardianApprovalRevoked(
        bytes32 indexed actionId, address indexed guardian, GuardianActionKind kind
    );
    event GuardianExecuted(
        bytes32 indexed actionId, GuardianActionKind kind, address addrParam, uint256 numParam
    );
    event KeeperRotated(address indexed oldKeeper, address indexed newKeeper);
    event MaxDripBpsUpdated(uint16 oldBps, uint16 newBps);
    event GuardianReplaced(uint256 indexed slot, address indexed oldGuardian, address indexed newGuardian);
    event PausedStateChanged(bool paused);

    uint16 public immutable NETUID;
    uint256 public immutable SINK_COUNT;
    bytes32 public immutable SINK_SALT;
    uint32 public immutable ROOT_TIMELOCK_DELAY;
    uint32 public immutable MIN_ROOT_INTERVAL;

    address[3] public guardians;
    address public keeper;
    uint16 public maxDailyDripBps;
    bool public paused;

    uint64 public guardianEpoch;
    mapping(bytes32 => mapping(address => uint64)) public guardianApprovedAt;

    uint64 public activeEpoch;
    bytes32 public activeMerkleRoot;
    uint64 public activeCumulativeLiabilityRao;
    uint64 public totalClaimedRao;
    uint64 public totalDeliveredRao;
    uint64 public totalRoundingAbsorbedRao;
    uint64 public lastRootActivatedAt;

    PendingRoot public pendingRoot;
    mapping(bytes32 => uint64) public claimedRao;

    modifier onlyKeeper() {
        if (msg.sender != keeper) revert NotKeeper();
        _;
    }

    modifier onlyGuardian() {
        if (!_isGuardian(msg.sender)) revert NotGuardian();
        _;
    }

    modifier whenNotPaused() {
        if (paused) revert VaultPaused();
        _;
    }

    constructor(
        uint16 netuid,
        uint256 sinkCount,
        address[3] memory initialGuardians,
        address initialKeeper,
        uint16 initialMaxDailyDripBps,
        uint32 rootTimelockDelay,
        uint32 minRootInterval
    ) {
        if (
            netuid == 0 || sinkCount == 0 || sinkCount > 16 || initialKeeper == address(0)
                || initialMaxDailyDripBps < 10 || initialMaxDailyDripBps > MAX_DRIP_CEILING_BPS
                || rootTimelockDelay < MIN_TIMELOCK_DELAY || rootTimelockDelay > MAX_TIMELOCK_DELAY
                || minRootInterval < MIN_ALLOWED_INTERVAL
        ) {
            revert InvalidConfig();
        }
        if (
            initialGuardians[0] == address(0) || initialGuardians[1] == address(0)
                || initialGuardians[2] == address(0) || initialGuardians[0] == initialGuardians[1]
                || initialGuardians[0] == initialGuardians[2] || initialGuardians[1] == initialGuardians[2]
                || initialGuardians[0] == initialKeeper || initialGuardians[1] == initialKeeper
                || initialGuardians[2] == initialKeeper
        ) {
            revert InvalidConfig();
        }

        NETUID = netuid;
        SINK_COUNT = sinkCount;
        guardians = initialGuardians;
        keeper = initialKeeper;
        maxDailyDripBps = initialMaxDailyDripBps;
        ROOT_TIMELOCK_DELAY = rootTimelockDelay;
        MIN_ROOT_INTERVAL = minRootInterval;

        bytes32 me = IAddressMapping(ADDRESS_MAPPING).addressMapping(address(this));
        bytes32 parentHash = block.number > 0 ? blockhash(block.number - 1) : bytes32(0);
        bytes32 chosenSalt = bytes32(0);
        bool found = false;
        for (uint256 attempt = 0; attempt < 32; attempt++) {
            bytes32 salt =
                attempt == 0 ? bytes32(0) : keccak256(abi.encode(parentHash, address(this), attempt));
            bool free = true;
            for (uint256 i = 0; i <= sinkCount; i++) {
                bytes32 candidate = i < sinkCount
                    ? _deriveWithSalt("CARBON_LOYALTY_SINK_V1", i, salt)
                    : _deriveWithSalt("CARBON_LOYALTY_PARKING_V1", 0, salt);
                (bool exists, bytes32 owner) = IStakingV2(STAKING_V2).getHotkeyOwner(candidate);
                if (exists && owner != me) {
                    free = false;
                    break;
                }
            }
            if (free) {
                chosenSalt = salt;
                found = true;
                break;
            }
        }
        if (!found) revert SinkTaken(0);
        SINK_SALT = chosenSalt;

        for (uint256 i = 0; i <= sinkCount; i++) {
            bytes32 hotkey = i < sinkCount
                ? _deriveWithSalt("CARBON_LOYALTY_SINK_V1", i, chosenSalt)
                : _deriveWithSalt("CARBON_LOYALTY_PARKING_V1", 0, chosenSalt);
            (bool ok,) = NEURON.call(abi.encodeCall(INeuron.tryAssociateHotkey, (hotkey)));
            (bool exists, bytes32 owner) = IStakingV2(STAKING_V2).getHotkeyOwner(hotkey);
            if (!ok || !exists || owner != me) revert SinkTaken(i);
        }
    }

    function _deriveWithSalt(string memory tag, uint256 index, bytes32 salt)
        private
        view
        returns (bytes32)
    {
        return salt == bytes32(0)
            ? keccak256(abi.encode(tag, block.chainid, address(this), index))
            : keccak256(abi.encode(tag, block.chainid, address(this), salt, index));
    }

    function _derive(string memory tag, uint256 index) private view returns (bytes32) {
        return _deriveWithSalt(tag, index, SINK_SALT);
    }

    function coldkey() public view returns (bytes32) {
        return IAddressMapping(ADDRESS_MAPPING).addressMapping(address(this));
    }

    function parkingHotkey() public view returns (bytes32) {
        return _derive("CARBON_LOYALTY_PARKING_V1", 0);
    }

    function sinkHotkey(uint256 index) public view returns (bytes32) {
        if (index >= SINK_COUNT) revert SinkIndexOutOfBounds();
        return _derive("CARBON_LOYALTY_SINK_V1", index);
    }

    function isSink(bytes32 hotkey) external view returns (bool) {
        for (uint256 i = 0; i < SINK_COUNT; i++) {
            if (hotkey == _derive("CARBON_LOYALTY_SINK_V1", i)) return true;
        }
        return false;
    }

    function parkedStakeRao() public view returns (uint256) {
        return IStakingV2(STAKING_V2).getStake(parkingHotkey(), coldkey(), NETUID);
    }

    function unclaimedLiabilityRao() public view returns (uint64) {
        return activeCumulativeLiabilityRao > totalClaimedRao
            ? activeCumulativeLiabilityRao - totalClaimedRao
            : 0;
    }

    function freeReservoirRao() public view returns (uint256) {
        uint256 parked = parkedStakeRao();
        uint256 reserved = uint256(unclaimedLiabilityRao())
            + (pendingRoot.exists ? uint256(pendingRoot.epochAllocationRao) : 0);
        return parked > reserved ? parked - reserved : 0;
    }

    /// @notice Anyone may pay the registration burn to register or re-register a derived sink hotkey on SN116.
    /// @dev Subtensor Frontier `SELFBALANCE` reports reducible balance (`free_balance - 500 rao ED`), so when a fresh
    ///      `0`-balance vault receives `msg.value`, `address(this).balance == msg.value - 500e9`. Capping `refund` at
    ///      `currentBalance - MIN_ED_RESERVE_WEI` avoids `balanceBefore - msg.value` underflow and guarantees `>= 1,000 rao`
    ///      reducible headroom (`1,500 rao` total free balance) remains on the vault without requiring pre-funding (`LOW-04`).
    function registerSink(uint256 index) external payable nonReentrant {
        bytes32 hotkey = sinkHotkey(index);
        uint256 limitRao = msg.value / 1e9;
        if (limitRao > type(uint64).max) revert LimitPriceOverflow();
        uint256 balanceBefore = address(this).balance;

        (bool ok,) = NEURON.call(abi.encodeCall(INeuron.registerLimit, (NETUID, hotkey, uint64(limitRao))));
        if (!ok) revert NeuronRegistrationFailed();

        uint256 currentBalance = address(this).balance;
        uint256 consumed = balanceBefore > currentBalance ? balanceBefore - currentBalance : 0;
        if (consumed > msg.value) revert InsufficientValueForBurn(consumed, msg.value);
        emit SinkRegistered(index, hotkey, msg.sender, consumed);

        uint256 nominalLeftover = msg.value - consumed;
        uint256 maxSendable =
            currentBalance > MIN_ED_RESERVE_WEI ? currentBalance - MIN_ED_RESERVE_WEI : 0;
        uint256 refund = nominalLeftover <= maxSendable ? nominalLeftover : maxSendable;
        if (refund > 0) {
            (bool sent,) = payable(msg.sender).call{value: refund}("");
            if (!sent) revert RefundError();
        }
    }

    /// @notice Explicit native TAO top-up for Substrate Existential Deposit headroom (no open `receive()`).
    function fundEdReserve() external payable {}

    /// @notice Sweeps staked Alpha from sink `index` onto the UID-less `parkingHotkey` (0 swap slippage).
    function park(uint256 index) public nonReentrant {
        _parkInternal(index);
    }

    /// @notice Fault-isolated sweep across all sinks (`M01`): both `getStake` and `moveStake` sit inside `_parkExternal`.
    function parkAll() external nonReentrant {
        for (uint256 i = 0; i < SINK_COUNT; i++) {
            try this._parkExternal(i) {} catch {
                emit ParkSkipped(i);
            }
        }
    }

    function _parkExternal(uint256 index) external {
        if (msg.sender != address(this)) revert NotSelf();
        _parkInternal(index);
    }

    function _parkInternal(uint256 index) private {
        bytes32 from = sinkHotkey(index);
        uint256 amount = IStakingV2(STAKING_V2).getStake(from, coldkey(), NETUID);
        if (amount == 0) return;
        (bool ok,) = STAKING_V2.call(
            abi.encodeCall(IStakingV2.moveStake, (from, parkingHotkey(), NETUID, NETUID, type(uint64).max))
        );
        if (!ok) revert ParkFailed();
        emit Parked(index, amount);
    }

    // ---- Merkle Root Lifecycle ----

    function computeLeaf(bytes32 recipientColdkey, uint64 cumulativeEntitlementRao)
        public
        view
        returns (bytes32)
    {
        return keccak256(
            bytes.concat(
                keccak256(
                    abi.encode(
                        "CARBON_LOYALTY_CLAIM_V1",
                        block.chainid,
                        address(this),
                        NETUID,
                        recipientColdkey,
                        cumulativeEntitlementRao
                    )
                )
            )
        );
    }

    /// @notice Keeper queues the next sequential cumulative Merkle root (`epoch == activeEpoch + 1`) subject to solvency and `maxDailyDripBps`.
    function queueEpochRoot(
        uint64 epoch,
        bytes32 merkleRoot,
        uint64 epochAllocationRao,
        uint64 cumulativeLiabilityRao
    ) external onlyKeeper whenNotPaused {
        if (pendingRoot.exists) revert PendingRootAlreadyExists();
        if (activeEpoch == type(uint64).max) revert InvalidEpoch(epoch, activeEpoch);
        uint64 expectedEpoch = activeEpoch + 1;
        if (epoch != expectedEpoch) revert InvalidEpoch(epoch, expectedEpoch);
        if (merkleRoot == bytes32(0)) revert InvalidMerkleRoot();
        if (epochAllocationRao == 0) revert NothingToClaim();

        uint64 expectedCumulative = activeCumulativeLiabilityRao + epochAllocationRao;
        if (cumulativeLiabilityRao != expectedCumulative) {
            revert LiabilityMismatch(expectedCumulative, cumulativeLiabilityRao);
        }

        uint256 parked = parkedStakeRao();
        uint256 currentlyReserved = uint256(unclaimedLiabilityRao());
        if (parked < currentlyReserved + uint256(epochAllocationRao)) {
            revert InsufficientFreeReservoir(
                parked > currentlyReserved ? parked - currentlyReserved : 0, epochAllocationRao
            );
        }

        uint256 availableBefore = parked - currentlyReserved;
        uint256 maxAllowed = (availableBefore * uint256(maxDailyDripBps)) / 10_000;
        if (uint256(epochAllocationRao) > maxAllowed) {
            revert DripCapExceeded(epochAllocationRao, maxAllowed);
        }

        uint64 afterTimelock = uint64(block.timestamp) + uint64(ROOT_TIMELOCK_DELAY);
        uint64 afterInterval =
            lastRootActivatedAt == 0 ? 0 : lastRootActivatedAt + uint64(MIN_ROOT_INTERVAL);
        uint64 executableAt = afterTimelock >= afterInterval ? afterTimelock : afterInterval;

        pendingRoot = PendingRoot({
            epoch: epoch,
            executableAt: executableAt,
            epochAllocationRao: epochAllocationRao,
            cumulativeLiabilityRao: cumulativeLiabilityRao,
            merkleRoot: merkleRoot,
            exists: true
        });

        emit EpochRootQueued(
            epoch, merkleRoot, epochAllocationRao, cumulativeLiabilityRao, executableAt
        );
    }

    /// @notice Anyone may activate a queued root once its timelock and minimum interval have elapsed.
    function activatePendingRoot() external whenNotPaused {
        if (!pendingRoot.exists) revert NoPendingRoot();
        if (block.timestamp < pendingRoot.executableAt) {
            revert TimelockNotExpired(pendingRoot.executableAt);
        }

        PendingRoot memory p = pendingRoot;
        delete pendingRoot;

        activeEpoch = p.epoch;
        activeMerkleRoot = p.merkleRoot;
        activeCumulativeLiabilityRao = p.cumulativeLiabilityRao;
        lastRootActivatedAt = uint64(block.timestamp);

        emit EpochRootActivated(p.epoch, p.merkleRoot, p.cumulativeLiabilityRao);
    }

    // ---- Automated Push & Permissionless Pull Payouts ----

    /// @notice Automated keeper pushes staked SN116 Alpha directly onto each holder's existing validator hotkey.
    /// @dev Enforces `expectedEpoch == activeEpoch` (`M02`), isolates both invalid proofs (`M02`) and reverted transfers,
    ///      and enforces the hard aggregate spending guard `totalClaimedRao + delta <= activeCumulativeLiabilityRao` (`C01`/`CRIT-01`).
    function pushPayoutBatch(uint64 expectedEpoch, PayoutItem[] calldata items)
        external
        onlyKeeper
        whenNotPaused
        nonReentrant
    {
        if (expectedEpoch != activeEpoch) revert InvalidEpoch(expectedEpoch, activeEpoch);
        bytes32 root = activeMerkleRoot;
        if (root == bytes32(0)) revert InvalidMerkleRoot();

        for (uint256 i = 0; i < items.length; i++) {
            PayoutItem calldata it = items[i];
            uint64 already = claimedRao[it.recipientColdkey];
            if (it.cumulativeEntitlementRao <= already) continue;

            uint64 delta = it.cumulativeEntitlementRao - already;
            bytes32 targetHk =
                it.targetValidatorHotkey == bytes32(0) ? parkingHotkey() : it.targetValidatorHotkey;

            bytes32 leaf = computeLeaf(it.recipientColdkey, it.cumulativeEntitlementRao);
            if (!MerkleProof.verifyCalldata(it.proof, root, leaf)) {
                emit PayoutSkipped(it.recipientColdkey, targetHk, delta, SkipReason.INVALID_PROOF);
                continue;
            }

            uint256 nextTotalClaimed = uint256(totalClaimedRao) + uint256(delta);
            if (nextTotalClaimed > uint256(activeCumulativeLiabilityRao)) {
                revert LiabilityCapExceeded(nextTotalClaimed, activeCumulativeLiabilityRao);
            }

            claimedRao[it.recipientColdkey] = it.cumulativeEntitlementRao;
            totalClaimedRao = uint64(nextTotalClaimed);

            try this._deliverStakeExternal(it.recipientColdkey, targetHk, delta) returns (
                uint64 deliveredRao
            ) {
                totalDeliveredRao += deliveredRao;
                totalRoundingAbsorbedRao += (delta - deliveredRao);
                emit PayoutDelivered(
                    it.recipientColdkey,
                    targetHk,
                    delta,
                    deliveredRao,
                    it.cumulativeEntitlementRao
                );
            } catch {
                claimedRao[it.recipientColdkey] = already;
                totalClaimedRao -= delta;
                emit PayoutSkipped(it.recipientColdkey, targetHk, delta, SkipReason.TRANSFER_FAILED);
            }
        }
    }

    /// @notice Emergency permissionless fallback onto `parkingHotkey()` (`HIGH-02`/`L02`): unlocks only if the automated
    ///         keeper has not pushed payouts within `KEEPER_GRACE_PERIOD` (`3 days`) after root activation, preventing
    ///         third-party front-running onto the `0%-APY` parking hotkey during normal operation.
    function claimToParkingHotkey(
        bytes32 recipientColdkey,
        uint64 cumulativeEntitlementRao,
        bytes32[] calldata proof
    ) external whenNotPaused nonReentrant {
        uint64 unlockAt = lastRootActivatedAt + KEEPER_GRACE_PERIOD;
        if (block.timestamp < unlockAt) {
            revert KeeperGracePeriodActive(unlockAt);
        }
        _claimVerified(recipientColdkey, parkingHotkey(), cumulativeEntitlementRao, proof);
    }

    /// @notice Builds the `<Bytes>...</Bytes>`-wrapped 32-byte challenge (`7 + 17 + 8 = 32` bytes) so browser wallets
    ///         (`Talisman` / `SubWallet` / `Polkadot.js` `signRaw`) and Ledger `ed25519` coldkeys verify via `0x0403` / `0x0402`.
    function delegateSignText(
        bytes32 recipientColdkey,
        bytes32 targetValidatorHotkey,
        uint64 cumulativeEntitlementRao
    ) public view returns (bytes32 out) {
        bytes32 h = keccak256(
            abi.encode(
                "CARBON_LOYALTY_DELEGATE_V1",
                block.chainid,
                address(this),
                recipientColdkey,
                targetValidatorHotkey,
                cumulativeEntitlementRao
            )
        );
        bytes memory table = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
        uint256 bits = uint256(h) >> 154; // 102 bits (17 x 6)
        uint256 mid;
        for (uint256 i = 0; i < 17; i++) {
            mid = (mid << 8) | uint8(table[(bits >> (96 - 6 * i)) & 63]);
        }
        out = bytes32((uint256(0x3c42797465733e) << 200) | (mid << 64) | uint256(0x3c2f42797465733e));
    }

    function delegateSignPayload(bytes32 wrapped) public pure returns (bytes17) {
        return bytes17(uint136(uint256(wrapped) >> 64));
    }

    /// @notice Immediate permissionless claim onto a custom `targetValidatorHotkey`, authenticated by the holder's
    ///         own Substrate `sr25519` or Ledger `ed25519` coldkey signature (`<Bytes>` 32-byte digest).
    function claimWithColdkeySig(
        bytes32 recipientColdkey,
        bytes32 targetValidatorHotkey,
        uint64 cumulativeEntitlementRao,
        bytes32[] calldata proof,
        bytes32 sigR,
        bytes32 sigS
    ) external whenNotPaused nonReentrant {
        bytes32 text = delegateSignText(recipientColdkey, targetValidatorHotkey, cumulativeEntitlementRao);
        _verifyColdkeySig(text, recipientColdkey, sigR, sigS);
        bytes32 hk = targetValidatorHotkey == bytes32(0) ? parkingHotkey() : targetValidatorHotkey;
        _claimVerified(recipientColdkey, hk, cumulativeEntitlementRao, proof);
    }

    function _verifyPrecompile(address precompile, bytes32 text, bytes32 key, bytes32 r, bytes32 s)
        private
        view
        returns (bool valid)
    {
        bytes4 sel = ISr25519Verify.verify.selector;
        assembly ("memory-safe") {
            let ptr := mload(0x40)
            mstore(ptr, sel)
            mstore(add(ptr, 0x04), text)
            mstore(add(ptr, 0x24), key)
            mstore(add(ptr, 0x44), r)
            mstore(add(ptr, 0x64), s)
            mstore(0x00, 0)
            let ok := staticcall(gas(), precompile, ptr, 0x84, 0x00, 0x20)
            if and(ok, eq(returndatasize(), 0x20)) {
                valid := eq(mload(0x00), 1)
            }
        }
    }

    /// @dev Rejects all 8 small-order Edwards25519 torsion keys and non-canonical y >= 2^255 - 19 before calling 0x0402.
    function _validEd25519Key(bytes32 key) private pure returns (bool) {
        uint256 y;
        assembly ("memory-safe") {
            for { let i := 32 } gt(i, 0) {} {
                i := sub(i, 1)
                y := or(shl(8, y), byte(i, key))
            }
        }
        y &= (uint256(1) << 255) - 1;
        uint256 p = (uint256(1) << 255) - 19;
        uint256 y8 = 0x05fc536d880238b13933c6d305acdfd5f098eff289f4c345b027b2c28f95e826;
        return y > 1 && y < p - 1 && y != y8 && y != p - y8;
    }

    function _verifyColdkeySig(bytes32 text, bytes32 key, bytes32 r, bytes32 s) private view {
        if (_verifyPrecompile(SR25519_VERIFY, text, key, r, s)) return;
        if (_validEd25519Key(key) && _verifyPrecompile(ED25519_VERIFY, text, key, r, s)) return;
        revert BadSignature();
    }

    function _claimVerified(
        bytes32 recipientColdkey,
        bytes32 targetHk,
        uint64 cumulativeEntitlementRao,
        bytes32[] calldata proof
    ) private {
        bytes32 root = activeMerkleRoot;
        if (root == bytes32(0)) revert InvalidMerkleRoot();
        uint64 already = claimedRao[recipientColdkey];
        if (cumulativeEntitlementRao <= already) revert NothingToClaim();

        bytes32 leaf = computeLeaf(recipientColdkey, cumulativeEntitlementRao);
        if (!MerkleProof.verifyCalldata(proof, root, leaf)) revert InvalidMerkleProof();

        uint64 delta = cumulativeEntitlementRao - already;
        uint256 nextTotalClaimed = uint256(totalClaimedRao) + uint256(delta);
        if (nextTotalClaimed > uint256(activeCumulativeLiabilityRao)) {
            revert LiabilityCapExceeded(nextTotalClaimed, activeCumulativeLiabilityRao);
        }

        claimedRao[recipientColdkey] = cumulativeEntitlementRao;
        totalClaimedRao = uint64(nextTotalClaimed);

        uint64 deliveredRao = _deliverStakeInternal(recipientColdkey, targetHk, delta);
        totalDeliveredRao += deliveredRao;
        totalRoundingAbsorbedRao += (delta - deliveredRao);
        emit PayoutDelivered(
            recipientColdkey, targetHk, delta, deliveredRao, cumulativeEntitlementRao
        );
    }

    function _deliverStakeExternal(bytes32 recipientColdkey, bytes32 targetHk, uint64 amountRao)
        external
        returns (uint64)
    {
        if (msg.sender != address(this)) revert NotSelf();
        return _deliverStakeInternal(recipientColdkey, targetHk, amountRao);
    }

    function _deliverStakeInternal(bytes32 recipientColdkey, bytes32 targetHk, uint64 amountRao)
        private
        returns (uint64 deliveredRao)
    {
        bytes32 parkHk = parkingHotkey();
        uint256 transferAmount = uint256(amountRao);
        if (targetHk != parkHk) {
            uint256 targetBefore = IStakingV2(STAKING_V2).getStake(targetHk, coldkey(), NETUID);
            (bool moved,) = STAKING_V2.call(
                abi.encodeCall(IStakingV2.moveStake, (parkHk, targetHk, NETUID, NETUID, amountRao))
            );
            if (!moved) revert StakeMoveFailed();
            uint256 targetAfter = IStakingV2(STAKING_V2).getStake(targetHk, coldkey(), NETUID);
            // Subtensor AlphaV2 U64F64 share conversion on validator hotkeys can round down by 1..few rao;
            // transfer and report the exact landed delta while enforcing <= MAX_SHARE_ROUNDING_RAO tolerance.
            if (targetAfter <= targetBefore) revert StakeMoveFailed();
            transferAmount = targetAfter - targetBefore;
            if (transferAmount > uint256(amountRao)) transferAmount = uint256(amountRao);
            if (uint256(amountRao) - transferAmount > MAX_SHARE_ROUNDING_RAO) revert StakeMoveFailed();
        }
        uint256 recipientBefore = IStakingV2(STAKING_V2).getStake(targetHk, recipientColdkey, NETUID);
        (bool transferred,) = STAKING_V2.call(
            abi.encodeCall(
                IStakingV2.transferStake, (recipientColdkey, targetHk, NETUID, NETUID, transferAmount)
            )
        );
        if (!transferred) revert StakeTransferFailed();
        uint256 recipientAfter = IStakingV2(STAKING_V2).getStake(targetHk, recipientColdkey, NETUID);
        if (recipientAfter <= recipientBefore) revert StakeTransferFailed();
        uint256 landed = recipientAfter - recipientBefore;
        if (landed > uint256(amountRao)) landed = uint256(amountRao);
        if (uint256(amountRao) - landed > MAX_SHARE_ROUNDING_RAO) revert StakeTransferFailed();
        return uint64(landed);
    }

    // ---- 2-of-3 Guardian Multisig ----

    function guardianActionId(GuardianActionKind kind, address addrParam, uint256 numParam)
        public
        view
        returns (bytes32)
    {
        return keccak256(
            abi.encode(
                "CARBON_LOYALTY_GUARDIAN_V1",
                block.chainid,
                address(this),
                guardianEpoch,
                kind,
                addrParam,
                numParam
            )
        );
    }

    function hasActiveGuardianApproval(bytes32 actionId, address guardian) public view returns (bool) {
        uint64 ts = guardianApprovedAt[actionId][guardian];
        return ts != 0 && block.timestamp <= uint256(ts) + uint256(GUARDIAN_APPROVAL_TTL);
    }

    function _validateGuardianParams(GuardianActionKind kind, address addrParam, uint256 numParam)
        private
        view
    {
        if (kind == GuardianActionKind.PAUSE || kind == GuardianActionKind.UNPAUSE) {
            if (addrParam != address(0) || numParam != 0) revert InvalidConfig();
        } else if (kind == GuardianActionKind.VETO_PENDING_ROOT) {
            if (addrParam != address(0)) revert InvalidConfig();
        } else if (kind == GuardianActionKind.ROTATE_KEEPER) {
            if (numParam != 0 || addrParam == address(0) || _isGuardian(addrParam)) revert InvalidConfig();
        } else if (kind == GuardianActionKind.UPDATE_MAX_DRIP_BPS) {
            if (addrParam != address(0) || numParam < 10 || numParam > MAX_DRIP_CEILING_BPS) {
                revert InvalidConfig();
            }
        } else if (kind == GuardianActionKind.REPLACE_GUARDIAN) {
            if (
                numParam >= 3 || addrParam == address(0) || addrParam == keeper
                    || _isGuardian(addrParam)
            ) {
                revert InvalidConfig();
            }
        }
    }

    function approveGuardianAction(GuardianActionKind kind, address addrParam, uint256 numParam)
        external
        onlyGuardian
    {
        _validateGuardianParams(kind, addrParam, numParam);
        bytes32 actionId = guardianActionId(kind, addrParam, numParam);
        guardianApprovedAt[actionId][msg.sender] = uint64(block.timestamp);

        uint256 count = 0;
        for (uint256 i = 0; i < 3; i++) {
            if (hasActiveGuardianApproval(actionId, guardians[i])) count++;
        }
        emit GuardianApproved(actionId, msg.sender, kind, count);

        if (count >= 2) {
            guardianEpoch += 1;
            _executeGuardianAction(actionId, kind, addrParam, numParam);
        }
    }

    function revokeGuardianApproval(GuardianActionKind kind, address addrParam, uint256 numParam)
        external
        onlyGuardian
    {
        bytes32 actionId = guardianActionId(kind, addrParam, numParam);
        delete guardianApprovedAt[actionId][msg.sender];
        emit GuardianApprovalRevoked(actionId, msg.sender, kind);
    }

    function _executeGuardianAction(
        bytes32 actionId,
        GuardianActionKind kind,
        address addrParam,
        uint256 numParam
    ) private {
        _validateGuardianParams(kind, addrParam, numParam);
        if (kind == GuardianActionKind.PAUSE) {
            paused = true;
            emit PausedStateChanged(true);
        } else if (kind == GuardianActionKind.UNPAUSE) {
            paused = false;
            emit PausedStateChanged(false);
        } else if (kind == GuardianActionKind.VETO_PENDING_ROOT) {
            if (!pendingRoot.exists) revert NoPendingRoot();
            // L01: Bind veto to the exact queued epoch (`numParam`) so stale votes never veto a newer root
            if (numParam != uint256(pendingRoot.epoch)) {
                revert InvalidEpoch(uint64(numParam), pendingRoot.epoch);
            }
            uint64 ep = pendingRoot.epoch;
            bytes32 rt = pendingRoot.merkleRoot;
            delete pendingRoot;
            emit PendingRootVetoed(ep, rt);
        } else if (kind == GuardianActionKind.ROTATE_KEEPER) {
            // L01: Incident rotation automatically cancels any unactivated root queued by the outgoing keeper
            if (pendingRoot.exists) {
                uint64 ep = pendingRoot.epoch;
                bytes32 rt = pendingRoot.merkleRoot;
                delete pendingRoot;
                emit PendingRootVetoed(ep, rt);
            }
            address old = keeper;
            keeper = addrParam;
            emit KeeperRotated(old, addrParam);
        } else if (kind == GuardianActionKind.UPDATE_MAX_DRIP_BPS) {
            uint16 oldBps = maxDailyDripBps;
            maxDailyDripBps = uint16(numParam);
            emit MaxDripBpsUpdated(oldBps, uint16(numParam));
        } else if (kind == GuardianActionKind.REPLACE_GUARDIAN) {
            address oldG = guardians[numParam];
            guardians[numParam] = addrParam;
            emit GuardianReplaced(numParam, oldG, addrParam);
        }
        emit GuardianExecuted(actionId, kind, addrParam, numParam);
    }

    function _isGuardian(address who) private view returns (bool) {
        return who == guardians[0] || who == guardians[1] || who == guardians[2];
    }
}
