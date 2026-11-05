// Full dry run on Hardhat's in-process chain (no wallet, no faucet needed):
//   python3 evidence/make_fake_pack.py
//   npx hardhat run scripts/demo_local.ts
import { network } from "hardhat";
import { loadPack } from "./lib.js";
import { execFileSync } from "node:child_process";

const packDir = process.env.PACK ?? "runs/demo_fake__20261105T000000Z__0001";
const pack = loadPack(packDir);
const { ethers } = await network.getOrCreate();
const [team, stranger] = await ethers.getSigners();

const c = await ethers.deployContract("BacktestAnchor");
const dep = await c.deploymentTransaction()!.wait();
console.log(`1) deployed BacktestAnchor at ${await c.getAddress()}  (deploy gas ${dep!.gasUsed})`);

const rc = await (await c.anchor(pack.merkle_root, pack.run_id)).wait();
console.log(`2) anchored ${pack.run_label}  gas ${rc!.gasUsed}`);

const [root, ts, bn, idx] = await c.getRecord(team.address, pack.run_id);
console.log(`3) read back: root ${root === pack.merkle_root ? "MATCHES" : "DIFFERS"}, block ${bn}, ts ${ts}, trial #${idx}`);

try { await c.anchor(ethers.sha256("0x01"), pack.run_id); console.log("4) !!! overwrite succeeded"); }
catch { console.log("4) overwrite attempt -> reverted (write-once OK)"); }

const proof = JSON.parse(execFileSync("python3", ["evidence/make_pack.py", packDir, "--proof", "equity.csv"]).toString());
const good = await c.verifyProof(proof.root, proof.name, proof.fileHash, proof.proof, proof.isRight);
const bad = await c.verifyProof(proof.root, proof.name, ethers.sha256("0xdead"), proof.proof, proof.isRight);
console.log(`5) on-chain Merkle proof for equity.csv: genuine=${good}, tampered=${bad}`);

console.log(`6) stranger isAnchored(ours)? ${await c.isAnchored(stranger.address, pack.run_id, pack.merkle_root)}; ` +
  `team trial count = ${await c.anchorCount(team.address)}`);
