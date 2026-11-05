import { expect } from "chai";
import { network } from "hardhat";
import { readFileSync } from "node:fs";

const { ethers } = await network.create();

const sha = (s: string) => ethers.sha256(ethers.toUtf8Bytes(s));
const ROOT_A = sha("root A");
const ROOT_B = sha("root B");
const RUN_1 = sha("ma_cross__20261110T120000Z__0001");
const RUN_2 = sha("ma_cross__20261110T120000Z__0002");
const ZERO = ethers.ZeroHash;

async function deploy() {
  const [team, other] = await ethers.getSigners();
  const c = await ethers.deployContract("BacktestAnchor");
  return { c, team, other };
}

describe("BacktestAnchor", function () {
  describe("anchor()", function () {
    it("stores the record and emits Anchored with index 1", async function () {
      const { c, team } = await deploy();
      const tx = await c.anchor(ROOT_A, RUN_1);
      const rc = await tx.wait();
      const blk = await ethers.provider.getBlock(rc!.blockNumber);

      await expect(tx)
        .to.emit(c, "Anchored")
        .withArgs(team.address, RUN_1, ROOT_A, 1n, BigInt(blk!.timestamp));

      const [root, ts, bn, idx] = await c.getRecord(team.address, RUN_1);
      expect(root).to.equal(ROOT_A);
      expect(ts).to.equal(BigInt(blk!.timestamp));
      expect(bn).to.equal(BigInt(rc!.blockNumber));
      expect(idx).to.equal(1n);
    });

    it("is write-once: the same runId can never be overwritten (even with the same root)", async function () {
      const { c, team } = await deploy();
      await c.anchor(ROOT_A, RUN_1);
      await expect(c.anchor(ROOT_B, RUN_1))
        .to.be.revertedWithCustomError(c, "AlreadyAnchored")
        .withArgs(team.address, RUN_1);
      await expect(c.anchor(ROOT_A, RUN_1)).to.be.revertedWithCustomError(c, "AlreadyAnchored");
      const [root] = await c.getRecord(team.address, RUN_1);
      expect(root).to.equal(ROOT_A); // original still there
    });

    it("rejects zero root and zero runId", async function () {
      const { c } = await deploy();
      await expect(c.anchor(ZERO, RUN_1)).to.be.revertedWithCustomError(c, "ZeroRoot");
      await expect(c.anchor(ROOT_A, ZERO)).to.be.revertedWithCustomError(c, "ZeroRunId");
    });

    it("a stranger anchoring our runId first cannot block or overwrite us", async function () {
      const { c, team, other } = await deploy();
      await c.connect(other).anchor(ROOT_B, RUN_1); // front-run attempt
      await c.connect(team).anchor(ROOT_A, RUN_1); // still works
      expect(await c.isAnchored(team.address, RUN_1, ROOT_A)).to.equal(true);
      expect(await c.isAnchored(team.address, RUN_1, ROOT_B)).to.equal(false);
      expect(await c.isAnchored(other.address, RUN_1, ROOT_B)).to.equal(true);
    });
  });

  describe("trial counters", function () {
    it("counts anchors per submitter and globally, and never goes down", async function () {
      const { c, team, other } = await deploy();
      expect(await c.anchorCount(team.address)).to.equal(0n);
      await c.anchor(ROOT_A, RUN_1);
      await c.anchor(ROOT_B, RUN_2);
      await c.connect(other).anchor(ROOT_A, RUN_1);
      await expect(c.anchor(ROOT_A, RUN_1)).to.be.revert(ethers); // failed tx must not count
      expect(await c.anchorCount(team.address)).to.equal(2n);
      expect(await c.anchorCount(other.address)).to.equal(1n);
      expect(await c.totalAnchors()).to.equal(3n);
      const [, , , idx2] = await c.getRecord(team.address, RUN_2);
      expect(idx2).to.equal(2n);
    });
  });

  describe("reads", function () {
    it("missing record returns zeros and isAnchored=false", async function () {
      const { c, team } = await deploy();
      const [root, ts, bn, idx] = await c.getRecord(team.address, RUN_1);
      expect([root, ts, bn, idx]).to.deep.equal([ZERO, 0n, 0n, 0n]);
      expect(await c.isAnchored(team.address, RUN_1, ROOT_A)).to.equal(false);
      expect(await c.isAnchored(team.address, RUN_1, ZERO)).to.equal(false);
    });
  });

  describe("no backdoor", function () {
    it("exposes no owner / admin / setter / delete / upgrade functions", async function () {
      const { c } = await deploy();
      const fns = c.interface.fragments
        .filter((f) => f.type === "function")
        .map((f: any) => f.name)
        .sort();
      expect(fns).to.deep.equal(
        ["anchor", "anchorCount", "getRecord", "isAnchored", "totalAnchors", "verifyProof"].sort(),
      );
    });

    it("cannot receive ETH (no custody)", async function () {
      const { c, team } = await deploy();
      await expect(team.sendTransaction({ to: await c.getAddress(), value: 1n })).to.be.revert(ethers);
    });
  });

  describe("verifyProof() agrees with the Python reference (evidence/bt_evidence.py)", function () {
    const vectors = JSON.parse(
      readFileSync(new URL("./fixtures/merkle_vectors.json", import.meta.url), "utf8"),
    );

    it(`accepts all ${vectors.length} valid proofs (trees of 1..7 leaves)`, async function () {
      const { c } = await deploy();
      for (const v of vectors) {
        expect(await c.verifyProof(v.root, v.name, v.fileHash, v.proof, v.isRight), `${v.n}/${v.name}`).to
          .equal(true);
      }
    });

    it("rejects a tampered file hash, a renamed leaf, and a wrong root", async function () {
      const { c } = await deploy();
      const v = vectors.find((x: any) => x.n === 5 && x.name === "file_2.csv");
      expect(await c.verifyProof(v.root, v.name, sha("tampered"), v.proof, v.isRight)).to.equal(false);
      expect(await c.verifyProof(v.root, "file_9.csv", v.fileHash, v.proof, v.isRight)).to.equal(false);
      expect(await c.verifyProof(ROOT_A, v.name, v.fileHash, v.proof, v.isRight)).to.equal(false);
    });
  });
});
