// Anchor one evidence pack:
//   PACK=runs/<label> npx hardhat run scripts/anchor.ts --network sepolia
// Writes anchors/<label>.json (tx hash, block, explorer link) for Huang/Xue.
import { network } from "hardhat";
import { mkdirSync, writeFileSync, existsSync } from "node:fs";
import { anchorAddress, loadPack, EXPLORERS } from "./lib.js";

const packDir = process.env.PACK;
if (!packDir) throw new Error("set PACK=runs/<run_label>");
const pack = loadPack(packDir);
const { ethers } = await network.getOrCreate();
const chainId = (await ethers.provider.getNetwork()).chainId;
const [signer] = await ethers.getSigners();
const c = await ethers.getContractAt("BacktestAnchor", anchorAddress(chainId), signer);

const out = `anchors/${pack.run_label}.json`;
if (existsSync(out)) throw new Error(`${out} already exists — this run was anchored before`);
if (await c.isAnchored(signer.address, pack.run_id, pack.merkle_root)) throw new Error("already anchored on-chain");

console.log(`anchoring ${pack.run_label}\n  runId ${pack.run_id}\n  root  ${pack.merkle_root}\n  from  ${signer.address}`);
const tx = await c.anchor(pack.merkle_root, pack.run_id);
const rc = await tx.wait();
const [, ts, bn, idx] = await c.getRecord(signer.address, pack.run_id);
const ex = EXPLORERS[chainId.toString()];
const rec = {
  run_label: pack.run_label, run_id: pack.run_id, merkle_root: pack.merkle_root,
  chain_id: chainId.toString(), contract: await c.getAddress(), submitter: signer.address,
  tx_hash: tx.hash, block_number: Number(bn), block_timestamp: Number(ts), index: Number(idx),
  gas_used: rc!.gasUsed.toString(), effective_gas_price_wei: (rc!.gasPrice ?? 0n).toString(),
  fee_wei: (rc!.gasUsed * (rc!.gasPrice ?? 0n)).toString(),
  explorer_tx: ex ? `${ex}/tx/${tx.hash}` : null,
};
mkdirSync("anchors", { recursive: true });
writeFileSync(out, JSON.stringify(rec, null, 2) + "\n");
console.log(`done: block ${bn}, gas ${rc!.gasUsed}, index #${idx}\n  -> ${out}` + (rec.explorer_tx ? `\n  ${rec.explorer_tx}` : ""));
