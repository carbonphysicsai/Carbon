// SPDX-License-Identifier: MIT

/*
Derived from TreasuryController.sol of qbittensor-labs/enigma, commit 9913c93599cfbf4ac301fa990973aa7db28f368a
(typed, capped, expiring proposals in front of a timelock vault). The validator voting is replaced by a member registry.
The MIT License (MIT)
Copyright © 2026 qBitTensor Labs
Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
documentation files (the “Software”), to deal in the Software without restriction, including without limitation
the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software,
and to permit persons to whom the Software is furnished to do so, subject to the following conditions:
The above copyright notice and this permission notice shall be included in all copies or substantial portions of
the Software.
THE SOFTWARE IS PROVIDED “AS IS”, WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO
THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL
THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION
OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER
DEALINGS IN THE SOFTWARE.
Parts of the original are based upon the Church of Rao Treasury Contract
(https://github.com/bittensor-church/treasury-contract).
*/

// NOT AUDITED. NOT DEPLOYED. Local-chain tests only (owner line G-LEAD-70).
pragma solidity ^0.8.24;

import {ReentrancyGuard} from "@openzeppelin/contracts/utils/ReentrancyGuard.sol";
import {CarbonTreasuryVault} from "./CarbonTreasuryVault.sol";
import {
    BALANCE_TRANSFER,
    STAKING_V2,
    ED25519_VERIFY,
    SR25519_VERIFY,
    IBalanceTransfer,
    IStakingV2,
    ISr25519Verify
} from "./Precompiles.sol";

// Every field is an OWNER value. 0 = UNSET, and the constructor refuses it (except the two addresses, which are read
// only when the matching rule says so).
struct CouncilConfig {
    uint16 netuid;
    uint256 minHoldAlpha; // OWNER: rao of alpha on netuid
    uint8 holdForm; // OWNER: 1 = plain stake, 2 = native perpetual lock
    uint8 registrationPath; // OWNER: 1 = admin admits / removes, 2 = council vote admits / removes
    uint8 proposerRule; // OWNER: 1 = admin only, 2 = any eligible member, 3 = both
    address admin; // OWNER: used only by registrationPath 1 and proposerRule 1 / 3
    uint8 guardianRule; // OWNER: 1 = no guardian, 2 = guardian may cancel (veto only, never pay)
    address guardian; // OWNER: used only by guardianRule 2
    uint8 teamRule; // OWNER: 1 = no team seats, 2 = team holds >= MIN & votes on membership only, 3 = team holds >= MIN & votes on all,
        // 4 = stake-exempt contributor seats (no MIN hold, effective vote share capped at teamMaxShareBps, never passes with 0 holders)
    uint16 teamSeatCapPlusOne; // OWNER: team seat cap + 1, so that a cap of 0 is an explicit 1
    uint16 teamMaxShareBps; // OWNER: used only by teamRule 4 (1 .. 4999 bps max contributor share of effective vote)
    uint8 carbonPayoutRule; // OWNER: 1 = refuse payouts to excluded (Carbon) coldkeys, 2 = allow
    uint16 seatCap; // OWNER
    uint16 minEligible; // OWNER: fewest eligible members for a proposal to open
    uint16 quorumBps; // OWNER: (for + against) / eligible at the snapshot
    uint16 successBps; // OWNER: for / (for + against)
    uint32 minSeatAge; // OWNER: blocks a seat must exist before a snapshot counts it
    uint64 memberTerm; // OWNER: blocks until a seat lapses
    uint32 votingPeriod; // OWNER: blocks
    uint32 finalizeWindow; // OWNER: blocks after the vote in which it can be finalized
    uint32 executeWindow; // OWNER: seconds after the timelock in which it can be executed
    uint32 timelockDelay; // OWNER: seconds
    uint256 alphaCap; // OWNER: rao of alpha out per capPeriod (transfer + unstake)
    uint256 taoCap; // OWNER: rao of TAO out per capPeriod
    uint32 capPeriod; // OWNER: seconds
    uint8 maxHotkeys; // OWNER: hotkeys one member may declare
    uint8 sinkCount; // OWNER: vault-derived sink hotkeys (at most 16)
    uint8 recoveryRule; // OWNER: 1 = none (a council that lapses stays locked), 2 = the members left may vote members in,
        // 3 = the recoverer may seat members; 2 and 3 only after recoveryDelay blocks below minEligible, never a payout
    address recoverer; // OWNER: used only by recoveryRule 3
    uint32 recoveryDelay; // OWNER: blocks
}

struct InitialMember {
    bytes32 coldkey;
    bool team;
    bytes32[] hotkeys; // strictly ascending
}

contract CarbonCouncil is ReentrancyGuard {
    enum Kind {
        None,
        AlphaTransfer,
        AlphaUnstake,
        TaoTransfer,
        AddMember,
        RemoveMember,
        AddExcluded
    }
    enum Status {
        None,
        Active,
        Queued,
        Executed,
        Defeated,
        Cancelled,
        Expired
    }

    struct Member {
        bool active;
        bool team;
        uint64 joinedAt;
        uint64 expiresAt;
        uint32 index;
        bytes32[] hotkeys;
    }

    struct Proposal {
        Kind kind;
        Status status;
        uint64 voteEnd;
        uint64 readyAt;
        uint32 eligible;
        uint32 holderEligible;
        uint256 amount; // rao, payouts only
        bytes32 dest; // transfers only
        bytes32 descriptionHash;
        address target;
        uint256 value;
        bytes data;
    }

    struct Auth {
        bytes32 member; // 0 = the admin path, msg.sender must be the admin
        bytes32 r;
        bytes32 s;
    }

    error OwnerValueUnset(string name);
    error BadValue(string name);
    error NotAdmin();
    error NotGuardian();
    error NotVault();
    error WrongPath();
    error BadSignature();
    error NotEligible();
    error NotMember();
    error AlreadyMember();
    error Excluded();
    error SeatsFull();
    error BadHotkeys();
    error WrongStatus();
    error VotingOpen();
    error VotingClosed();
    error AlreadyVoted();
    error CapExceeded();
    error TooFewEligible();
    error BadDestination();
    error UnknownProposal();
    error PastExecuteWindow();
    error LowGas();
    error NotRecoverer();
    error RecoveryClosed();
    error NotLapsed();

    event MemberAdded(bytes32 indexed coldkey, bool team);
    event MemberRemoved(bytes32 indexed coldkey);
    event HotkeysDeclared(bytes32 indexed coldkey, bytes32[] hotkeys);
    event MemberRenewed(bytes32 indexed coldkey, uint64 expiresAt);
    event Health(uint256 eligible, uint256 unhealthySince);
    event ExcludedAdded(bytes32 indexed coldkey);
    event Proposed(uint256 indexed id, Kind kind, uint32 eligible, uint64 voteEnd, bytes data, bytes32 descriptionHash);
    event Voted(uint256 indexed id, bytes32 indexed member, bool support);
    event VoteDropped(uint256 indexed id, bytes32 indexed member);
    event Finalized(uint256 indexed id, Status status, uint32 forVotes, uint32 againstVotes, uint32 eligible);
    event Executed(uint256 indexed id);
    event Cancelled(uint256 indexed id);

    CarbonTreasuryVault public immutable vault;
    bytes32 public immutable vaultColdkey;
    CouncilConfig private _cfg;

    bytes32[] private _memberList;
    mapping(bytes32 => Member) private _members;
    uint256 public teamSeats;
    mapping(bytes32 => bool) public excluded;
    mapping(bytes32 => uint256) public nonces;

    uint256 public proposalCount;
    mapping(uint256 => Proposal) private _proposals;
    mapping(uint256 => mapping(bytes32 => bool)) public snapshotEligible;
    mapping(uint256 => mapping(bytes32 => bool)) public snapshotTeam;
    mapping(uint256 => mapping(bytes32 => uint8)) public voteOf; // 0 none, 1 against, 2 for
    mapping(uint256 => bytes32[]) private _voters;
    mapping(bytes32 => mapping(uint256 => uint256)) public spent; // asset => period => rao

    /// @dev 0 = healthy at the last check; else the block at which checkHealth first saw fewer than minEligible.
    uint256 public unhealthySince;
    uint256 public recoverySeats; // seats opened since then
    uint256 public lastRecovery; // block of the last one

    /// @dev One native read costs about 5,000 gas on v494. The cap is per read, and no read starts unless it is available.
    uint256 public constant READ_GAS = 50_000;
    uint256 public constant MAX_READS = 500; // seatCap x reads per seat
    bytes32 public constant ASSET_ALPHA = keccak256("ALPHA");
    bytes32 public constant ASSET_TAO = keccak256("TAO");

    constructor(CouncilConfig memory c, bytes32[] memory excludedColdkeys, InitialMember[] memory initial) {
        _requireSet(c, excludedColdkeys.length, initial.length);
        _cfg = c;

        address[] memory only = new address[](1);
        only[0] = address(this);
        vault = new CarbonTreasuryVault(c.timelockDelay, only, c.netuid, c.sinkCount);
        vaultColdkey = vault.coldkey();
        if (vaultColdkey == bytes32(0)) revert BadValue("vaultColdkey");
        (bool okS,) = _read(abi.encodeCall(IStakingV2.getStake, (vault.parkingHotkey(), vaultColdkey, c.netuid)), 1);
        (bool okH,) = c.holdForm == 2
            ? _read(abi.encodeCall(IStakingV2.getColdkeyLock, (vaultColdkey, c.netuid)), 5)
            : _read(abi.encodeCall(IStakingV2.getColdkeyCollateral, (c.netuid, vaultColdkey)), 1);
        if (!okS || !okH) revert BadValue("staking reads");
        bytes memory dummySig = abi.encodeCall(ISr25519Verify.verify, (bytes32(0), bytes32(0), bytes32(0), bytes32(0)));
        (bool okSr, bytes memory retSr) = SR25519_VERIFY.staticcall(dummySig);
        (bool okEd, bytes memory retEd) = ED25519_VERIFY.staticcall(dummySig);
        if (
            !okSr || retSr.length != 32 || uint256(bytes32(retSr)) > 1 || !okEd || retEd.length != 32
                || uint256(bytes32(retEd)) > 1
        ) _bad("sig reads");

        _addExcluded(vaultColdkey);
        for (uint256 i = 0; i < excludedColdkeys.length; i++) {
            _addExcluded(excludedColdkeys[i]);
        }
        uint256 initialHolders;
        for (uint256 i = 0; i < initial.length; i++) {
            _addMember(initial[i].coldkey, initial[i].team, initial[i].hotkeys);
            if (!initial[i].team) initialHolders++;
        }
        if ((c.teamRule == 2 || c.teamRule == 4) && initialHolders < c.minEligible) {
            revert OwnerValueUnset("initialMembers");
        }
    }

    function _requireSet(CouncilConfig memory c, uint256 nExcluded, uint256 nInitial) private pure {
        if (c.netuid == 0) revert OwnerValueUnset("netuid");
        if (c.minHoldAlpha == 0) revert OwnerValueUnset("minHoldAlpha");
        if (c.holdForm == 0) revert OwnerValueUnset("holdForm");
        if (c.holdForm > 2) revert BadValue("holdForm");
        if (c.registrationPath == 0) revert OwnerValueUnset("registrationPath");
        if (c.registrationPath > 2) revert BadValue("registrationPath");
        if (c.proposerRule == 0) revert OwnerValueUnset("proposerRule");
        if (c.proposerRule > 3) revert BadValue("proposerRule");
        bool needsAdmin = c.registrationPath == 1 || c.proposerRule != 2;
        if (needsAdmin && c.admin == address(0)) revert OwnerValueUnset("admin");
        if (!needsAdmin && c.admin != address(0)) revert BadValue("admin");
        if (c.guardianRule == 0) revert OwnerValueUnset("guardianRule");
        if (c.guardianRule > 2) revert BadValue("guardianRule");
        if (c.guardianRule == 2 && c.guardian == address(0)) revert OwnerValueUnset("guardian");
        if (c.guardianRule == 1 && c.guardian != address(0)) revert BadValue("guardian");
        if (c.guardianRule == 2 && c.guardian == c.admin) _bad("guardian");
        if (c.teamRule == 0) revert OwnerValueUnset("teamRule");
        if (c.teamRule > 4) revert BadValue("teamRule");
        if (c.teamSeatCapPlusOne == 0) revert OwnerValueUnset("teamSeatCapPlusOne");
        if (c.teamRule == 1 && c.teamSeatCapPlusOne != 1) revert BadValue("teamSeatCapPlusOne");
        if (c.teamRule == 4 && c.teamMaxShareBps == 0) revert OwnerValueUnset("teamMaxShareBps");
        if (c.teamRule == 4 && c.teamMaxShareBps >= 5000) revert BadValue("teamMaxShareBps");
        if (c.teamRule != 4 && c.teamMaxShareBps != 0) revert BadValue("teamMaxShareBps");
        if (c.carbonPayoutRule == 0) revert OwnerValueUnset("carbonPayoutRule");
        if (c.carbonPayoutRule > 2) revert BadValue("carbonPayoutRule");
        if (c.seatCap == 0) revert OwnerValueUnset("seatCap");
        if (c.minEligible == 0) revert OwnerValueUnset("minEligible");
        if (c.minEligible > c.seatCap) revert BadValue("minEligible");
        if (c.quorumBps == 0) revert OwnerValueUnset("quorumBps");
        if (c.quorumBps > 10_000) revert BadValue("quorumBps");
        if (c.successBps == 0) revert OwnerValueUnset("successBps");
        if (c.successBps > 10_000) revert BadValue("successBps");
        if (c.teamRule == 4 && c.successBps <= c.teamMaxShareBps) revert BadValue("successBps");
        if (c.minSeatAge == 0) revert OwnerValueUnset("minSeatAge");
        if (c.memberTerm == 0) revert OwnerValueUnset("memberTerm");
        if (c.votingPeriod == 0) revert OwnerValueUnset("votingPeriod");
        if (c.finalizeWindow == 0) revert OwnerValueUnset("finalizeWindow");
        if (c.executeWindow == 0) revert OwnerValueUnset("executeWindow");
        if (c.timelockDelay == 0) revert OwnerValueUnset("timelockDelay");
        if (c.alphaCap == 0) revert OwnerValueUnset("alphaCap");
        if (c.taoCap == 0) revert OwnerValueUnset("taoCap");
        if (c.capPeriod == 0) revert OwnerValueUnset("capPeriod");
        if (c.maxHotkeys == 0) revert OwnerValueUnset("maxHotkeys");
        if (c.sinkCount == 0) revert OwnerValueUnset("sinkCount");
        if (c.sinkCount > 16) revert BadValue("sinkCount");
        if (c.recoveryRule == 0) revert OwnerValueUnset("recoveryRule");
        if (c.recoveryRule > 3 || (c.recoveryRule == 2 && c.registrationPath != 2)) revert BadValue("recoveryRule");
        if (c.recoveryRule == 3 && c.recoverer == address(0)) revert OwnerValueUnset("recoverer");
        if (c.recoveryRule != 3 && c.recoverer != address(0)) revert BadValue("recoverer");
        if (c.recoveryRule == 3 && (c.recoverer == c.admin || (c.guardianRule == 2 && c.recoverer == c.guardian))) {
            _bad("recoverer");
        }
        if (c.recoveryDelay == 0) revert OwnerValueUnset("recoveryDelay");
        if (c.recoveryRule != 1 && c.recoveryDelay <= uint256(c.minSeatAge) + c.votingPeriod) {
            revert BadValue("recoveryDelay");
        }
        if (c.memberTerm <= uint256(c.minSeatAge) + c.votingPeriod) revert BadValue("memberTerm");
        if (uint256(c.seatCap) * (c.holdForm == 2 ? 1 : uint256(c.maxHotkeys) + 1) > MAX_READS) {
            revert BadValue("seatCap x maxHotkeys");
        }
        if (nExcluded == 0) revert OwnerValueUnset("excludedColdkeys");
        if (nInitial < c.minEligible) revert OwnerValueUnset("initialMembers");
    }

    // ---------------------------------------------------------------- views

    function config() external view returns (CouncilConfig memory) {
        return _cfg;
    }

    function members() external view returns (bytes32[] memory) {
        return _memberList;
    }

    function member(bytes32 coldkey) external view returns (Member memory) {
        return _members[coldkey];
    }

    function voters(uint256 id) external view returns (bytes32[] memory) {
        return _voters[id];
    }

    function proposal(uint256 id) external view returns (Proposal memory) {
        return _proposals[id];
    }

    /// @notice What the member holds NOW on the subnet in the configured hold form, in rao of ALPHA. Plain stake = the sum
    /// over the declared hotkeys minus the coldkey's miner collateral (as the council app counts it), floored at 0.
    /// A failed read counts as 0: it can cost a vote, never add one.
    function holding(bytes32 coldkey) public view returns (uint256 total) {
        if (_cfg.holdForm == 2) {
            // words: exists, hotkey, locked_mass, conviction, is_perpetual
            (bool okLock, uint256[5] memory w) =
                _read(abi.encodeCall(IStakingV2.getColdkeyLock, (coldkey, _cfg.netuid)), 5);
            return okLock && w[0] == 1 && w[4] == 1 ? w[2] : 0;
        }
        bytes32[] storage hotkeys = _members[coldkey].hotkeys;
        for (uint256 i = 0; i < hotkeys.length; i++) {
            (bool ok, uint256[5] memory s) =
                _read(abi.encodeCall(IStakingV2.getStake, (hotkeys[i], coldkey, _cfg.netuid)), 1);
            if (ok && s[0] <= type(uint64).max) total += s[0];
        }
        (bool got, uint256[5] memory c) =
            _read(abi.encodeCall(IStakingV2.getColdkeyCollateral, (_cfg.netuid, coldkey)), 1);
        if (!got) return 0;
        return total > c[0] ? total - c[0] : 0;
    }

    /// @dev Copies only the first `words` words, whatever the callee returns, and spends at most READ_GAS. Refuses to run
    /// short of gas: otherwise whoever sends finalize could starve the reads and have the votes dropped.
    function _read(bytes memory data, uint256 words) private view returns (bool ok, uint256[5] memory out) {
        if (gasleft() < READ_GAS + READ_GAS / 32 + 5_000) revert LowGas();
        address target = STAKING_V2;
        uint256 cap = READ_GAS;
        uint256 size = words * 32;
        assembly ("memory-safe") {
            ok := staticcall(cap, target, add(data, 32), mload(data), out, size)
            if lt(returndatasize(), size) { ok := 0 }
        }
    }

    function _holdsOrExempt(bytes32 coldkey, bool team) private view returns (bool) {
        return (_cfg.teamRule == 4 && team) || holding(coldkey) >= _cfg.minHoldAlpha;
    }

    /// @notice Seat is live, old enough, not lapsed, not excluded, and holds >= MIN now (or is a stake-exempt contributor under teamRule 4).
    function isEligible(bytes32 coldkey) public view returns (bool) {
        Member storage m = _members[coldkey];
        return m.active && !excluded[coldkey] && block.number >= uint256(m.joinedAt) + _cfg.minSeatAge
            && block.number < m.expiresAt && _holdsOrExempt(coldkey, m.team);
    }

    // ---------------------------------------------------------------- signed text

    /// @notice Exact 32 bytes verified by precompiles 0x0403 (sr25519) and 0x0402 (Ledger ed25519): `<Bytes>` (7 B) +
    /// 17 printable base64url chars (102 bits of keccak256) + `</Bytes>` (8 B) = 32 bytes. Browser extensions
    /// (`signRaw({type:'bytes'})`) wrap the 17-byte payload from `signPayload(...)` into these exact 32 bytes; CLI signers
    /// sign the 32-byte `<Bytes>...</Bytes>` text directly.
    function signText(bytes32 action, bytes memory args) public view returns (bytes32 out) {
        bytes32 h = keccak256(abi.encode("CARBON_COUNCIL_V1", block.chainid, address(this), action, args));
        bytes memory table = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
        uint256 bits = uint256(h) >> 154; // 102 bits (17 x 6)
        uint256 mid;
        for (uint256 i = 0; i < 17; i++) {
            mid = (mid << 8) | uint8(table[(bits >> (96 - 6 * i)) & 63]);
        }
        out = bytes32((uint256(0x3c42797465733e) << 200) | (mid << 64) | uint256(0x3c2f42797465733e));
    }

    /// @notice The 17-byte inner challenge passed as `data` to `extension.signer.signRaw({address, data, type: 'bytes'})`.
    function signPayload(bytes32 wrapped) public pure returns (bytes17) {
        return bytes17(uint136(uint256(wrapped) >> 64));
    }

    function voteText(uint256 id, bytes32 memberKey, bool support) public view returns (bytes32) {
        return signText("VOTE", abi.encode(id, memberKey, support));
    }

    function joinText(bytes32 memberKey, bool team, bytes32[] memory hotkeys) public view returns (bytes32) {
        return signText("JOIN", abi.encode(memberKey, team, hotkeys, nonces[memberKey]));
    }

    function hotkeysText(bytes32 memberKey, bytes32[] memory hotkeys) public view returns (bytes32) {
        return signText("HOTKEYS", abi.encode(memberKey, hotkeys, nonces[memberKey]));
    }

    function resignText(bytes32 memberKey) public view returns (bytes32) {
        return signText("RESIGN", abi.encode(memberKey, nonces[memberKey]));
    }

    function proposeText(
        bytes32 memberKey,
        Kind kind,
        address target,
        uint256 value,
        bytes memory data,
        bytes32 descriptionHash
    ) public view returns (bytes32) {
        return signText(
            "PROPOSE",
            abi.encode(memberKey, kind, target, value, keccak256(data), descriptionHash, nonces[memberKey])
        );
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

    /// @dev Rejects all 8 small-order Edwards25519 torsion keys (E(F_p)[8]: y in {0, 1, p-1, y8, p-y8}), negative-zero
    /// sign aliases, and all non-canonical y >= p = 2^255 - 19 encodings before invoking Subtensor's cofactorless 0x0402.
    /// Every remaining point on E(F_p) has order divisible by the 252-bit prime L (>= 2^126 discrete-log hardness), and
    /// Ristretto255 (0x0403) vs Edwards25519 (0x0402) compressions have algebraically independent discrete logarithms.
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

    function _verify(bytes32 text, bytes32 key, bytes32 r, bytes32 s) private view {
        if (_verifyPrecompile(SR25519_VERIFY, text, key, r, s)) return;
        if (_validEd25519Key(key) && _verifyPrecompile(ED25519_VERIFY, text, key, r, s)) return;
        revert BadSignature();
    }

    // ---------------------------------------------------------------- registry

    /// @notice registrationPath 1. The member's own signature is required, so nobody is seated without consent.
    function adminAddMember(bytes32 coldkey, bool team, bytes32[] calldata hotkeys, bytes32 r, bytes32 s) external {
        _onlyAdminPath();
        _verify(joinText(coldkey, team, hotkeys), coldkey, r, s);
        nonces[coldkey]++;
        _addMember(coldkey, team, hotkeys);
    }

    /// @notice registrationPath 1. Active eligible Holders cannot be removed by admin; removal of an ineligible
    /// Holder or Contributor does not touch proposals whose snapshot already counted the seat.
    function adminRemoveMember(bytes32 coldkey) external {
        _onlyAdminPath();
        if (!_members[coldkey].team && isEligible(coldkey)) revert NotLapsed();
        _removeMember(coldkey);
    }

    function resign(bytes32 coldkey, bytes32 r, bytes32 s) external {
        _verify(resignText(coldkey), coldkey, r, s);
        nonces[coldkey]++;
        _removeMember(coldkey);
    }

    function declareHotkeys(bytes32 coldkey, bytes32[] calldata hotkeys, bytes32 r, bytes32 s) external {
        if (!_members[coldkey].active) revert NotMember();
        _verify(hotkeysText(coldkey, hotkeys), coldkey, r, s);
        nonces[coldkey]++;
        _setHotkeys(coldkey, hotkeys);
    }

    function renewText(bytes32 memberKey) public view returns (bytes32) {
        return signText("RENEW", abi.encode(memberKey, nonces[memberKey]));
    }

    /// @notice A seat is renewed by its own member, who must hold MIN now (unless stake-exempt under teamRule 4). A lapsed seat may be renewed too.
    function renew(bytes32 coldkey, bytes32 r, bytes32 s) external {
        Member storage m = _members[coldkey];
        if (!m.active) revert NotMember();
        if (excluded[coldkey] || !_holdsOrExempt(coldkey, m.team)) revert NotEligible();
        _verify(renewText(coldkey), coldkey, r, s);
        nonces[coldkey]++;
        m.expiresAt = uint64(block.number + _cfg.memberTerm);
        emit MemberRenewed(coldkey, m.expiresAt);
    }

    /// @notice Frees a seat nobody renewed for a whole further term, so dead seats cannot fill the council, and never below
    /// minEligible seats. Only the recoverer (rule 3), while recovery is open, may free a lapsed seat earlier: if anyone
    /// could, a mass lapse would let an attacker empty the council before its members renew.
    function pruneLapsed(bytes32 coldkey) external {
        uint256 end = _members[coldkey].expiresAt;
        if (block.number < end) revert NotLapsed();
        if (!(_cfg.recoveryRule == 3 && msg.sender == _cfg.recoverer && _recoveryOpen())) {
            if (block.number < end + _cfg.memberTerm) revert NotLapsed();
            if (_members[coldkey].active) {
                uint256 floorCount = (_cfg.teamRule == 2 || _cfg.teamRule == 4)
                    ? (_members[coldkey].team ? type(uint256).max : _memberList.length - teamSeats)
                    : _memberList.length;
                if (floorCount <= _cfg.minEligible) revert TooFewEligible();
            }
        }
        _removeMember(coldkey);
    }

    function _recoveryOpen() private view returns (bool) {
        return unhealthySince != 0 && block.number >= unhealthySince + _cfg.recoveryDelay;
    }

    /// @notice Anyone. Starts, keeps or stops the recovery clock from what is true in this block.
    function checkHealth() public returns (uint256 eligible) {
        for (uint256 i = 0; i < _memberList.length; i++) {
            if ((_cfg.teamRule == 2 || _cfg.teamRule == 4) && _members[_memberList[i]].team) continue;
            if (isEligible(_memberList[i])) eligible++;
        }
        if (eligible >= _cfg.minEligible) {
            unhealthySince = 0;
            recoverySeats = 0;
        } else if (unhealthySince == 0) {
            unhealthySince = block.number;
        }
        emit Health(eligible, unhealthySince);
    }

    /// @dev Opens ONE more recovery seat, only while the council is short NOW and has been for recoveryDelay blocks.
    function _useRecoverySeat() private {
        uint256 eligible = checkHealth();
        if (!_recoveryOpen()) revert RecoveryClosed();
        // a seat opened longer ago than this is either eligible by now (already counted) or of no use: it must not block
        // recovery. Rule 3 seats count from minSeatAge on; rule 2 seats need a vote first.
        uint256 window = _cfg.recoveryRule == 3 ? _cfg.minSeatAge : _cfg.recoveryDelay;
        if (recoverySeats > 0 && block.number >= lastRecovery + window) recoverySeats = 0;
        if (eligible + recoverySeats >= _cfg.minEligible) revert RecoveryClosed();
        recoverySeats++;
        lastRecovery = block.number;
    }

    /// @notice recoveryRule 3. Seats a consenting member; cannot pay, vote, remove or exclude anyone.
    function recoverAddMember(bytes32 coldkey, bytes32[] calldata hotkeys, bytes32 r, bytes32 s) external {
        if (_cfg.recoveryRule != 3 || msg.sender != _cfg.recoverer) revert NotRecoverer();
        _useRecoverySeat();
        _verify(joinText(coldkey, false, hotkeys), coldkey, r, s);
        nonces[coldkey]++;
        _addMember(coldkey, false, hotkeys);
    }

    function voteAddMember(bytes32 coldkey, bool team, bytes32[] calldata hotkeys) external {
        _onlyVault();
        _addMember(coldkey, team, hotkeys);
    }

    function voteRemoveMember(bytes32 coldkey) external {
        _onlyVault();
        _removeMember(coldkey);
    }

    function voteAddExcluded(bytes32 coldkey) external {
        _onlyVault();
        if (_members[coldkey].active) _removeMember(coldkey);
        _addExcluded(coldkey);
    }

    function _onlyVault() private view {
        if (msg.sender != address(vault)) revert NotVault();
    }

    function _onlyAdminPath() private view {
        if (_cfg.registrationPath != 1) revert WrongPath();
        if (msg.sender != _cfg.admin) revert NotAdmin();
    }

    function _bad(string memory name) private pure {
        revert BadValue(name);
    }

    function _requireNotSink(bytes32 hotkey) private view {
        if (vault.isSink(hotkey)) _bad("hotkey"); // park() first: anyone can move a sink's alpha at any time
    }

    function _addExcluded(bytes32 coldkey) private {
        if (coldkey == bytes32(0)) _bad("excluded");
        excluded[coldkey] = true;
        emit ExcludedAdded(coldkey);
    }

    function _addMember(bytes32 coldkey, bool team, bytes32[] memory hotkeys) private {
        if (coldkey == bytes32(0)) _bad("member");
        if (excluded[coldkey]) revert Excluded();
        Member storage m = _members[coldkey];
        if (m.active) revert AlreadyMember();
        if (_memberList.length >= _cfg.seatCap) revert SeatsFull();
        if (team) {
            if (teamSeats + 1 >= _cfg.teamSeatCapPlusOne) revert SeatsFull();
            teamSeats++;
        }
        m.active = true;
        m.team = team;
        m.joinedAt = uint64(block.number);
        m.expiresAt = uint64(block.number + _cfg.memberTerm);
        m.index = uint32(_memberList.length);
        _memberList.push(coldkey);
        _setHotkeys(coldkey, hotkeys);
        emit MemberAdded(coldkey, team);
    }

    function _setHotkeys(bytes32 coldkey, bytes32[] memory hotkeys) private {
        bool allowEmpty = _cfg.teamRule == 4 && _members[coldkey].team;
        if ((!allowEmpty && hotkeys.length == 0) || hotkeys.length > _cfg.maxHotkeys) revert BadHotkeys();
        for (uint256 i = 1; i < hotkeys.length; i++) {
            if (hotkeys[i] <= hotkeys[i - 1]) revert BadHotkeys(); // ascending, so no hotkey is counted twice
        }
        _members[coldkey].hotkeys = hotkeys;
        emit HotkeysDeclared(coldkey, hotkeys);
    }

    function _removeMember(bytes32 coldkey) private {
        Member storage m = _members[coldkey];
        if (!m.active) revert NotMember();
        bytes32 last = _memberList[_memberList.length - 1];
        _memberList[m.index] = last;
        _members[last].index = m.index;
        _memberList.pop();
        m.active = false;
        if (m.team) teamSeats--;
        emit MemberRemoved(coldkey);
    }

    // ---------------------------------------------------------------- propose

    function proposeAlphaTransfer(
        Auth calldata auth,
        bytes32 destinationColdkey,
        bytes32 hotkey,
        uint256 amount,
        bytes32 descriptionHash
    ) external returns (uint256) {
        _checkPayout(destinationColdkey, amount, _cfg.alphaCap);
        _requireNotSink(hotkey);
        bytes memory data = abi.encodeCall(
            IStakingV2.transferStake, (destinationColdkey, hotkey, _cfg.netuid, _cfg.netuid, amount)
        );
        return _propose(auth, Kind.AlphaTransfer, amount, STAKING_V2, 0, data, descriptionHash, destinationColdkey);
    }

    /// @notice Sell vault alpha to TAO that stays in the vault. limitPrice (rao TAO per alpha) is mandatory, all or nothing.
    function proposeAlphaUnstake(
        Auth calldata auth,
        bytes32 hotkey,
        uint256 amount,
        uint256 limitPrice,
        bytes32 descriptionHash
    ) external returns (uint256) {
        if (_cfg.admin == address(0) && _cfg.guardian == address(0)) revert NotAdmin();
        if (amount == 0 || amount > _cfg.alphaCap || amount > type(uint64).max) revert CapExceeded();
        if (limitPrice == 0 || limitPrice > type(uint64).max) _bad("limitPrice");
        _requireNotSink(hotkey);
        bytes memory data =
            abi.encodeCall(IStakingV2.removeStakeLimit, (hotkey, amount, limitPrice, false, _cfg.netuid));
        return _propose(auth, Kind.AlphaUnstake, amount, STAKING_V2, 0, data, descriptionHash, 0);
    }

    /// @param amount rao of TAO (9 decimals)
    function proposeTaoTransfer(
        Auth calldata auth,
        bytes32 destinationColdkey,
        uint256 amount,
        bytes32 descriptionHash
    ) external returns (uint256) {
        _checkPayout(destinationColdkey, amount, _cfg.taoCap);
        bytes memory data = abi.encodeCall(IBalanceTransfer.transfer, (destinationColdkey));
        return _propose(
            auth, Kind.TaoTransfer, amount, BALANCE_TRANSFER, amount * 1e9, data, descriptionHash, destinationColdkey
        );
    }

    /// @notice registrationPath 2. (r, s) is the candidate's consent to exactly this seat.
    function proposeAddMember(
        Auth calldata auth,
        bytes32 coldkey,
        bool team,
        bytes32[] calldata hotkeys,
        bytes32 r,
        bytes32 s,
        bytes32 descriptionHash
    ) external returns (uint256) {
        if (_cfg.registrationPath != 2) revert WrongPath();
        if (excluded[coldkey]) revert Excluded();
        _verify(joinText(coldkey, team, hotkeys), coldkey, r, s);
        nonces[coldkey]++;
        bytes memory data = abi.encodeCall(this.voteAddMember, (coldkey, team, hotkeys));
        return _propose(auth, Kind.AddMember, 0, address(this), 0, data, descriptionHash, 0);
    }

    function proposeRemoveMember(Auth calldata auth, bytes32 coldkey, bytes32 descriptionHash)
        external
        returns (uint256)
    {
        if (_cfg.registrationPath != 2) revert WrongPath();
        bytes memory data = abi.encodeCall(this.voteRemoveMember, (coldkey));
        return _propose(auth, Kind.RemoveMember, 0, address(this), 0, data, descriptionHash, 0);
    }

    function proposeAddExcluded(Auth calldata auth, bytes32 coldkey, bytes32 descriptionHash)
        external
        returns (uint256)
    {
        bytes memory data = abi.encodeCall(this.voteAddExcluded, (coldkey));
        return _propose(auth, Kind.AddExcluded, 0, address(this), 0, data, descriptionHash, 0);
    }

    function _checkPayout(bytes32 dest, uint256 amount, uint256 cap) private view {
        if (dest == bytes32(0) || dest == vaultColdkey) revert BadDestination();
        if (_cfg.carbonPayoutRule == 1 && excluded[dest]) revert BadDestination();
        if (amount == 0 || amount > cap || amount > type(uint64).max) revert CapExceeded();
    }

    function _propose(
        Auth calldata auth,
        Kind kind,
        uint256 amount,
        address target,
        uint256 value,
        bytes memory data,
        bytes32 descriptionHash,
        bytes32 dest
    ) private returns (uint256 id) {
        if (auth.member == bytes32(0)) {
            if (_cfg.proposerRule == 2 || msg.sender != _cfg.admin) revert NotAdmin();
        } else {
            if (_cfg.proposerRule == 1 || !isEligible(auth.member)) revert NotEligible();
            _verify(proposeText(auth.member, kind, target, value, data, descriptionHash), auth.member, auth.r, auth.s);
            nonces[auth.member]++;
        }

        id = ++proposalCount;
        uint32 eligible;
        uint32 holderEligible;
        bool payout = kind == Kind.AlphaTransfer || kind == Kind.AlphaUnstake || kind == Kind.TaoTransfer;
        for (uint256 i = 0; i < _memberList.length; i++) {
            bytes32 m = _memberList[i];
            bool isTeam = _members[m].team;
            if (payout && _cfg.teamRule == 2 && isTeam) continue;
            if (isEligible(m)) {
                snapshotEligible[id][m] = true;
                if (isTeam) snapshotTeam[id][m] = true;
                else holderEligible++;
                eligible++;
            }
        }
        uint32 healthCount = (_cfg.teamRule == 2 || _cfg.teamRule == 4) ? holderEligible : eligible;
        if (healthCount < _cfg.minEligible) {
            if (_cfg.recoveryRule != 2 || kind != Kind.AddMember || healthCount == 0) revert TooFewEligible();
            _useRecoverySeat();
        }

        Proposal storage p = _proposals[id];
        p.kind = kind;
        p.status = Status.Active;
        p.voteEnd = uint64(block.number + _cfg.votingPeriod);
        p.eligible = eligible;
        p.holderEligible = holderEligible;
        p.amount = amount;
        p.descriptionHash = descriptionHash;
        p.dest = dest;
        p.target = target;
        p.value = value;
        p.data = data;
        emit Proposed(id, kind, eligible, p.voteEnd, data, descriptionHash);
    }

    // ---------------------------------------------------------------- vote

    /// @notice Anyone may relay the member's signature.
    function castVote(uint256 id, bytes32 memberKey, bool support, bytes32 r, bytes32 s) external {
        Proposal storage p = _proposals[id];
        if (p.status != Status.Active) revert WrongStatus();
        if (block.number > p.voteEnd) revert VotingClosed();
        if (!_stillCounts(id, memberKey)) revert NotEligible();
        if (voteOf[id][memberKey] != 0) revert AlreadyVoted();
        _verify(voteText(id, memberKey, support), memberKey, r, s);
        voteOf[id][memberKey] = support ? 2 : 1;
        _voters[id].push(memberKey);
        emit Voted(id, memberKey, support);
    }

    /// @dev Snapshot eligibility AND the holding now (unless stake-exempt contributor at snapshot) AND not excluded since.
    /// An admin removal does not void a live vote.
    function _stillCounts(uint256 id, bytes32 memberKey) private view returns (bool) {
        return snapshotEligible[id][memberKey] && !excluded[memberKey] && _holdsOrExempt(memberKey, snapshotTeam[id][memberKey]);
    }

    /// @notice After the vote: every holder voter must hold MIN in the SAME block, or the vote is dropped. This is what stops
    /// one stack of alpha from backing two coldkeys' votes one after the other. Under teamRule 4, contributor votes are also
    /// bounded at teamMaxShareBps of effective weight and never pass a proposal with zero holder votes.
    function finalize(uint256 id) external nonReentrant {
        Proposal storage p = _proposals[id];
        if (p.status != Status.Active) revert WrongStatus();
        if (block.number <= p.voteEnd) revert VotingOpen();
        uint32 forVotes;
        uint32 againstVotes;
        uint32 teamFor;
        uint32 teamAgainst;
        Status result = Status.Expired;
        if (block.number <= uint256(p.voteEnd) + _cfg.finalizeWindow) {
            bytes32[] storage list = _voters[id];
            for (uint256 i = 0; i < list.length; i++) {
                bytes32 v = list[i];
                if (!_stillCounts(id, v)) {
                    emit VoteDropped(id, v);
                    continue;
                }
                bool isFor = voteOf[id][v] == 2;
                if (isFor) forVotes++;
                else againstVotes++;
                if (snapshotTeam[id][v]) {
                    if (isFor) teamFor++;
                    else teamAgainst++;
                }
            }
            uint256 cast = uint256(forVotes) + againstVotes;
            uint256 holderCast = cast - teamFor - teamAgainst;
            bool passed = cast * 10_000 >= uint256(p.eligible) * _cfg.quorumBps && cast > 0
                && ((_cfg.teamRule != 2 && _cfg.teamRule != 4)
                    || holderCast * 10_000 >= uint256(p.holderEligible) * _cfg.quorumBps)
                && _passesThreshold(forVotes, againstVotes, teamFor, teamAgainst);
            result = passed ? Status.Queued : Status.Defeated;
        }
        p.status = result;
        if (result == Status.Queued) {
            p.readyAt = uint64(block.timestamp + _cfg.timelockDelay);
            vault.schedule(p.target, p.value, p.data, bytes32(0), bytes32(id), _cfg.timelockDelay);
        }
        emit Finalized(id, result, forVotes, againstVotes, p.eligible);
    }

    function _passesThreshold(uint32 forVotes, uint32 againstVotes, uint32 teamFor, uint32 teamAgainst)
        private
        view
        returns (bool)
    {
        uint256 cast = uint256(forVotes) + againstVotes;
        if (_cfg.teamRule != 4) {
            return uint256(forVotes) * 10_000 >= cast * _cfg.successBps;
        }
        uint256 teamCast = uint256(teamFor) + teamAgainst;
        uint256 holderCast = cast - teamCast;
        if (holderCast == 0) return false;
        if (teamCast * 10_000 <= cast * _cfg.teamMaxShareBps) {
            return uint256(forVotes) * 10_000 >= cast * _cfg.successBps;
        }
        uint256 holderFor = uint256(forVotes) - teamFor;
        uint256 wH = teamCast * (10_000 - _cfg.teamMaxShareBps);
        uint256 wT = holderCast * _cfg.teamMaxShareBps;
        uint256 weightedFor = holderFor * wH + uint256(teamFor) * wT;
        uint256 weightedCast = holderCast * teamCast * 10_000;
        return weightedFor * 10_000 >= weightedCast * _cfg.successBps;
    }

    // ---------------------------------------------------------------- execute / cancel

    /// @notice Anyone may execute a queued proposal after the timelock, except AlphaUnstake which requires admin or
    /// guardian to prevent atomic AMM sandwiching (H-01). Caps bind here; the vault has no other executor.
    function execute(uint256 id) external nonReentrant {
        Proposal storage p = _proposals[id];
        if (p.status != Status.Queued) revert WrongStatus();
        if (p.kind == Kind.AlphaUnstake && msg.sender != _cfg.admin && msg.sender != _cfg.guardian) revert NotAdmin();
        if (block.timestamp > uint256(p.readyAt) + _cfg.executeWindow) revert PastExecuteWindow();
        if (_cfg.carbonPayoutRule == 1 && p.dest != bytes32(0) && excluded[p.dest]) revert BadDestination();
        p.status = Status.Executed;
        if (p.kind == Kind.AlphaTransfer || p.kind == Kind.AlphaUnstake) _spend(ASSET_ALPHA, p.amount, _cfg.alphaCap);
        else if (p.kind == Kind.TaoTransfer) _spend(ASSET_TAO, p.amount, _cfg.taoCap);
        vault.execute(p.target, p.value, p.data, bytes32(0), bytes32(id));
        emit Executed(id);
    }

    /// @dev this bucket + the previous bucket <= cap, so no window of capPeriod seconds can exceed the cap.
    function _spend(bytes32 asset, uint256 amount, uint256 cap) private {
        uint256 period = block.timestamp / _cfg.capPeriod;
        uint256 used = spent[asset][period] + (period == 0 ? 0 : spent[asset][period - 1]);
        if (used + amount > cap) revert CapExceeded();
        spent[asset][period] += amount;
    }

    /// @notice Closes a queued proposal whose execute window has passed, so it can never run.
    function expire(uint256 id) external {
        Proposal storage p = _proposals[id];
        if (p.status != Status.Queued) revert WrongStatus();
        if (block.timestamp <= uint256(p.readyAt) + _cfg.executeWindow) revert WrongStatus();
        p.status = Status.Expired;
        vault.cancel(operationId(id));
    }

    /// @notice Veto only. The guardian can stop a proposal and can do nothing else.
    function cancel(uint256 id) external {
        if (_cfg.guardianRule != 2 || msg.sender != _cfg.guardian) revert NotGuardian();
        Proposal storage p = _proposals[id];
        if (p.status == Status.Queued) vault.cancel(operationId(id));
        else if (p.status != Status.Active) revert WrongStatus();
        p.status = Status.Cancelled;
        emit Cancelled(id);
    }

    function operationId(uint256 id) public view returns (bytes32) {
        Proposal storage p = _proposals[id];
        if (p.status == Status.None) revert UnknownProposal();
        return vault.hashOperation(p.target, p.value, p.data, bytes32(0), bytes32(id));
    }
}
