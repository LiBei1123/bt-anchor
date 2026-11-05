// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;

/// @title BacktestAnchor
/// @notice Write-once, append-only registry of back-test evidence packs.
///         Each record binds (submitter, runId) to the Merkle root of an
///         evidence pack (see docs/EVIDENCE_PACK_SPEC.md).
/// @dev    Design choices:
///         - No owner, no admin, no upgrade, no delete: nobody (including us)
///           can change or remove a record after it is written.
///         - Records are keyed by (submitter, runId), so a third party cannot
///           front-run our runId and block us; a verifier checks that the
///           submitter is the team's published address.
///         - anchorCount[submitter] is a public, monotonic trial counter: it
///           shows how many runs an address has anchored in total.
contract BacktestAnchor {
    struct Record {
        bytes32 root;        // Merkle root of the evidence pack (SHA-256)
        uint64 timestamp;    // block.timestamp when anchored
        uint64 blockNumber;  // block.number when anchored
        uint64 index;        // 1-based position in submitter's history
    }

    /// submitter => runId => record
    mapping(address => mapping(bytes32 => Record)) private _records;

    /// submitter => number of runs anchored so far (trial counter)
    mapping(address => uint64) public anchorCount;

    /// global number of anchors across all submitters
    uint64 public totalAnchors;

    event Anchored(
        address indexed submitter,
        bytes32 indexed runId,
        bytes32 root,
        uint64 index,
        uint64 timestamp
    );

    error ZeroRoot();
    error ZeroRunId();
    error AlreadyAnchored(address submitter, bytes32 runId);

    /// @notice Anchor the Merkle root of one run's evidence pack.
    /// @param root  SHA-256 Merkle root of the evidence pack.
    /// @param runId bytes32 run identifier = SHA-256(UTF-8 run label).
    function anchor(bytes32 root, bytes32 runId) external returns (uint64 index) {
        if (root == bytes32(0)) revert ZeroRoot();
        if (runId == bytes32(0)) revert ZeroRunId();
        Record storage r = _records[msg.sender][runId];
        if (r.timestamp != 0) revert AlreadyAnchored(msg.sender, runId);

        index = ++anchorCount[msg.sender];
        unchecked { ++totalAnchors; }

        r.root = root;
        r.timestamp = uint64(block.timestamp);
        r.blockNumber = uint64(block.number);
        r.index = index;

        emit Anchored(msg.sender, runId, root, index, uint64(block.timestamp));
    }

    /// @notice Read a record. Returns all zeros if it does not exist.
    function getRecord(address submitter, bytes32 runId)
        external
        view
        returns (bytes32 root, uint64 timestamp, uint64 blockNumber, uint64 index)
    {
        Record storage r = _records[submitter][runId];
        return (r.root, r.timestamp, r.blockNumber, r.index);
    }

    /// @notice True iff `submitter` anchored exactly `root` under `runId`.
    function isAnchored(address submitter, bytes32 runId, bytes32 root) external view returns (bool) {
        Record storage r = _records[submitter][runId];
        return r.timestamp != 0 && r.root == root;
    }

    /// @notice Check a Merkle inclusion proof on-chain (same rules as
    ///         evidence/merkle.py): leaf = SHA256(0x00 || name || 0x00 || fileHash),
    ///         node = SHA256(0x01 || left || right). `isRight[i]` is true when
    ///         proof[i] sits to the RIGHT of the running hash.
    function verifyProof(
        bytes32 root,
        string calldata name,
        bytes32 fileHash,
        bytes32[] calldata proof,
        bool[] calldata isRight
    ) external pure returns (bool) {
        require(proof.length == isRight.length, "length mismatch");
        bytes32 h = sha256(abi.encodePacked(bytes1(0x00), bytes(name), bytes1(0x00), fileHash));
        for (uint256 i = 0; i < proof.length; i++) {
            h = isRight[i]
                ? sha256(abi.encodePacked(bytes1(0x01), h, proof[i]))
                : sha256(abi.encodePacked(bytes1(0x01), proof[i], h));
        }
        return h == root;
    }
}
