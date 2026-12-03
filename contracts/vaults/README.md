# Carbon Subnet 116 Protocol Vault Contracts (Finney `964`)

This directory contains the verbatim Solidity source files deployed live on **Bittensor Finney EVM (`chainId = 964`, Subnet `116`)** for Carbon's two keyless protocol vaults:

- `src/CarbonCouncil.sol`: On-chain holder governance controller (`0x9FE8274Af58DB23FC7c699A8d41C28Deb94BA46b`).
- `src/CarbonTreasuryVault.sol`: Keyless Community Treasury timelock vault (`0xA1347f50E6b8942Ff08E7725a10500eBC3c7F945`, `UID 498` & `UID 499`).
- `src/CarbonLoyaltyVault.sol`: Keyless, drip-capped, timelocked Merkle distribution vault (`0xa55494D4dB43f6280F181cB5e5872D4eb2dA26A8`, `UID 250` & `UID 251`).
- `src/Precompiles.sol`: Subtensor EVM precompile interfaces (`0x0402`, `0x0403`, `0x0800`, `0x0804`, `0x0805`, `0x080C`).

See [`docs/PROTOCOL_VAULTS.md`](../../docs/PROTOCOL_VAULTS.md) for the full emission routing registry, keyless coldkey proofs, and security invariants.

## Byte-for-Byte Finney Mainnet Bytecode Verification

All three contracts were compiled with Foundry using the exact settings pinned in `foundry.toml`:

- **Compiler:** `solc 0.8.28`
- **Optimizer:** enabled, `optimizer_runs = 1`, `via_ir = true`
- **EVM version:** `cancun`
- **Dependency:** `OpenZeppelin/openzeppelin-contracts` `v5.6.1`

> **Verbatim source note:** `CarbonCouncil.sol` and `CarbonTreasuryVault.sol` are published byte-for-byte identically to the revision compiled for Finney block `9,597,255` (including their early draft header comment) so that Foundry reproduces the exact on-chain bytecode and CBOR metadata hash without modification.

### 1. Verify Live Finney State & Bytecode Fingerprints (No Build Required)

```bash
node contracts/vaults/verify-mainnet-bytecode.mjs
```

### 2. Full Source-to-Mainnet Bytecode Reproduction (Foundry)

```bash
cd contracts/vaults
git clone --depth 1 --branch v5.6.1 https://github.com/OpenZeppelin/openzeppelin-contracts.git lib/openzeppelin-contracts
forge build
node verify-mainnet-bytecode.mjs --out out
```

The verifier fetches live `eth_getCode` for all three Finney addresses, masks Solidity constructor `immutableReferences` byte ranges, and asserts **100% byte-for-byte equality** between the locally compiled runtime bytecode and the deployed Finney mainnet bytecode.

## License

- `CarbonLoyaltyVault.sol` and `Precompiles.sol` are licensed under the MIT License (`LICENSE`).
- `CarbonCouncil.sol` and `CarbonTreasuryVault.sol` are derived from `qbittensor-labs/enigma` (MIT License, see `LICENSE.enigma-MIT`), with parts based upon `bittensor-church/treasury-contract`.
