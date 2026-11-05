import { existsSync, readFileSync } from "node:fs";
import path from "node:path";

export function loadPack(packDir: string) {
  const p = path.join(packDir, "pack.json");
  if (!existsSync(p)) throw new Error(`${p} not found — run: python3 evidence/make_pack.py ${packDir}`);
  return JSON.parse(readFileSync(p, "utf8")) as {
    run_label: string; run_id: string; merkle_root: string;
    leaves: { name: string; sha256: string; bytes: number }[];
  };
}

/** Address from env ANCHOR_ADDRESS, else from Ignition's deployment record for this chain. */
export function anchorAddress(chainId: bigint): string {
  if (process.env.ANCHOR_ADDRESS) return process.env.ANCHOR_ADDRESS;
  const f = `ignition/deployments/chain-${chainId}/deployed_addresses.json`;
  if (!existsSync(f)) throw new Error(`no ANCHOR_ADDRESS and no ${f}; deploy first`);
  return JSON.parse(readFileSync(f, "utf8"))["BacktestAnchorModule#BacktestAnchor"];
}

export const EXPLORERS: Record<string, string> = { "11155111": "https://sepolia.etherscan.io" };
