// SPDX-License-Identifier: MIT

/*
Derived from TreasuryVault.sol of qbittensor-labs/enigma, commit 9913c93599cfbf4ac301fa990973aa7db28f368a.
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

import {TimelockController} from "@openzeppelin/contracts/governance/TimelockController.sol";
import {NEURON, ADDRESS_MAPPING, STAKING_V2, INeuron, IAddressMapping, IStakingV2} from "./Precompiles.sol";

/// @notice Holds the treasury. Changes from the original:
/// - no account ever holds DEFAULT_ADMIN except the timelock itself (admin = 0 at construction);
/// - the council is the only proposer, canceller AND executor: there is no open executor, so nothing can be executed
///   around the council's cap accounting;
/// - STAKE_ADMIN / moveStake is removed: alpha leaves or moves only through a passed proposal;
/// - registerSink registers only hotkeys derived from this vault's address. Nobody holds a private key for them.
contract CarbonTreasuryVault is TimelockController {
    error NotASink();
    error SinkTaken(uint256 index);
    error ParkFailed();
    error NeuronRegistrationFailed();
    error RefundError();
    error LimitPriceOverflow();
    error InsufficientValueForBurn(uint256 burned, uint256 provided);

    event Parked(uint256 indexed index, uint256 amount);
    event SinkRegistered(uint256 indexed index, bytes32 hotkey, address indexed payer, uint256 paid);

    uint16 public immutable NETUID;
    uint256 public immutable SINK_COUNT;
    bytes32 public immutable SINK_SALT;

    constructor(uint256 minDelay, address[] memory council, uint16 netuid, uint256 sinkCount)
        TimelockController(minDelay, council, council, address(0))
    {
        NETUID = netuid;
        SINK_COUNT = sinkCount;
        // Claim every sink hotkey + parkingHotkey for this vault's coldkey in the deployment transaction (no burn, no UID yet).
        // Attempt 0 keeps SINK_SALT == 0; if a mempool griefer pre-claimed a predicted hotkey, rotate SINK_SALT across up to
        // 32 attempts mixed with blockhash(block.number - 1) before reverting SinkTaken(0).
        bytes32 me = IAddressMapping(ADDRESS_MAPPING).addressMapping(address(this));
        bytes32 parentHash = block.number > 0 ? blockhash(block.number - 1) : bytes32(0);
        bytes32 chosenSalt = bytes32(0);
        bool found = false;
        for (uint256 attempt = 0; attempt < 32; attempt++) {
            bytes32 salt = attempt == 0 ? bytes32(0) : keccak256(abi.encode(parentHash, address(this), attempt));
            bool free = true;
            for (uint256 i = 0; i <= sinkCount; i++) {
                bytes32 candidate = i < sinkCount
                    ? _deriveWithSalt("CARBON_TREASURY_SINK_V1", i, salt)
                    : _deriveWithSalt("CARBON_TREASURY_PARKING_V1", 0, salt);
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
                ? _deriveWithSalt("CARBON_TREASURY_SINK_V1", i, chosenSalt)
                : _deriveWithSalt("CARBON_TREASURY_PARKING_V1", 0, chosenSalt);
            (bool ok,) = NEURON.call(abi.encodeCall(INeuron.tryAssociateHotkey, (hotkey)));
            (bool exists, bytes32 owner) = IStakingV2(STAKING_V2).getHotkeyOwner(hotkey);
            if (!ok || !exists || owner != me) revert SinkTaken(i);
        }
    }

    function _deriveWithSalt(string memory tag, uint256 index, bytes32 salt) private view returns (bytes32) {
        return salt == bytes32(0)
            ? keccak256(abi.encode(tag, block.chainid, address(this), index))
            : keccak256(abi.encode(tag, block.chainid, address(this), salt, index));
    }

    function _derive(string memory tag, uint256 index) private view returns (bytes32) {
        return _deriveWithSalt(tag, index, SINK_SALT);
    }

    /// @notice Where the treasury's alpha rests. It never gets a UID (nothing here can register it), so stake on it counts
    /// toward no validator permit, earns no dividend and cannot become the single validator of a Null-consensus subnet.
    function parkingHotkey() public view returns (bytes32) {
        return _derive("CARBON_TREASURY_PARKING_V1", 0);
    }

    function isSink(bytes32 hotkey) external view returns (bool) {
        for (uint256 i = 0; i < SINK_COUNT; i++) {
            if (hotkey == _derive("CARBON_TREASURY_SINK_V1", i)) return true;
        }
        return false;
    }

    /// @notice Anyone. Moves a sink's whole alpha position to the parking hotkey: same coldkey, same subnet, no swap.
    function park(uint256 index) external {
        bytes32 from = sinkHotkey(index);
        uint256 amount = IStakingV2(STAKING_V2).getStake(from, coldkey(), NETUID);
        // u64 max = "the whole live position" to the runtime
        (bool ok,) = STAKING_V2.call(
            abi.encodeCall(IStakingV2.moveStake, (from, parkingHotkey(), NETUID, NETUID, type(uint64).max))
        );
        if (!ok) revert ParkFailed();
        emit Parked(index, amount);
    }

    function sinkHotkey(uint256 index) public view returns (bytes32) {
        if (index >= SINK_COUNT) revert NotASink();
        return _derive("CARBON_TREASURY_SINK_V1", index);
    }

    /// @notice The vault's substrate coldkey (blake2("evm:" ++ address)); no private key exists for it.
    function coldkey() public view returns (bytes32) {
        return IAddressMapping(ADDRESS_MAPPING).addressMapping(address(this));
    }

    /// @notice Anyone may pay the registration burn for a sink; only vault-derived hotkeys, owned by the vault coldkey.
    function registerSink(uint256 index) external payable {
        bytes32 hotkey = sinkHotkey(index);
        uint256 limitRao = msg.value / 1e9;
        if (limitRao > type(uint64).max) revert LimitPriceOverflow();
        uint256 balanceBefore = address(this).balance;

        (bool ok,) = NEURON.call(abi.encodeCall(INeuron.registerLimit, (NETUID, hotkey, uint64(limitRao))));
        if (!ok) revert NeuronRegistrationFailed();

        uint256 consumed = balanceBefore - address(this).balance;
        if (consumed > msg.value) revert InsufficientValueForBurn(consumed, msg.value);
        emit SinkRegistered(index, hotkey, msg.sender, consumed);

        uint256 refund = msg.value - consumed;
        if (refund > 0) {
            (bool sent,) = payable(msg.sender).call{value: refund}("");
            if (!sent) revert RefundError();
        }
    }
}
