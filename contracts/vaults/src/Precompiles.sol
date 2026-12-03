// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

// Subtensor v494..v497 precompiles used by the treasury (verified on local v494/v495, Bittensor Testnet 945 / SN567, and read-only Finney 964 probes). ABIs copied from precompiles/src/solidity/*.sol.
address constant BALANCE_TRANSFER = 0x0000000000000000000000000000000000000800;
address constant NEURON = 0x0000000000000000000000000000000000000804;
address constant STAKING_V2 = 0x0000000000000000000000000000000000000805;
address constant ADDRESS_MAPPING = 0x000000000000000000000000000000000000080C;
address constant ED25519_VERIFY = 0x0000000000000000000000000000000000000402;
address constant SR25519_VERIFY = 0x0000000000000000000000000000000000000403;

interface IBalanceTransfer {
    function transfer(bytes32 data) external payable;
}

interface INeuron {
    function registerLimit(uint16 netuid, bytes32 hotkey, uint64 limitPrice) external payable;
    function tryAssociateHotkey(bytes32 hotkey) external;
}

interface IAddressMapping {
    function addressMapping(address target) external view returns (bytes32);
}

interface ISr25519Verify {
    function verify(bytes32 message, bytes32 publicKey, bytes32 r, bytes32 s) external pure returns (bool);
}

struct ColdkeyLockInfo {
    bool exists;
    bytes32 hotkey;
    uint256 locked_mass;
    uint128 conviction;
    bool is_perpetual;
}

interface IStakingV2 {
    function transferStake(
        bytes32 destinationColdkey,
        bytes32 hotkey,
        uint256 originNetuid,
        uint256 destinationNetuid,
        uint256 amount
    ) external payable;
    function moveStake(
        bytes32 originHotkey,
        bytes32 destinationHotkey,
        uint256 originNetuid,
        uint256 destinationNetuid,
        uint256 amount
    ) external payable;
    function removeStakeLimit(bytes32 hotkey, uint256 amount, uint256 limitPrice, bool allowPartial, uint256 netuid)
        external
        payable;
    // ALPHA, in rao (9 decimals). getTotalColdkeyStakeOnSubnet is NOT used: it returns a simulated TAO swap value.
    function getStake(bytes32 hotkey, bytes32 coldkey, uint256 netuid) external view returns (uint256);
    function getHotkeyOwner(bytes32 hotkey) external view returns (bool exists, bytes32 owner);
    // alpha the coldkey has pledged as miner collateral on the subnet (it is part of its stake)
    function getColdkeyCollateral(uint16 netuid, bytes32 coldkey)
        external
        view
        returns (uint64 locked, bytes32[] memory hotkeys);
    function getColdkeyLock(bytes32 coldkey, uint256 netuid) external view returns (ColdkeyLockInfo memory);
}
