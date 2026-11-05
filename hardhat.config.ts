import { fileURLToPath } from "node:url";
import { configVariable, defineConfig } from "hardhat/config";
import hardhatToolboxMochaEthers from "@nomicfoundation/hardhat-toolbox-mocha-ethers";

export default defineConfig({
  plugins: [hardhatToolboxMochaEthers],
  solidity: {
    profiles: {
      default: {
        version: "0.8.28",
        // Use the solc-js compiler shipped in node_modules (pinned, works offline,
        // identical bytecode on every machine).
        path: fileURLToPath(new URL("./node_modules/solc/soljson.js", import.meta.url)),
        settings: { optimizer: { enabled: true, runs: 200 } },
      },
    },
  },
  networks: {
    // Ethereum Sepolia testnet (the network named in our proposal)
    sepolia: {
      type: "http",
      chainType: "l1",
      url: configVariable("SEPOLIA_RPC_URL"),
      accounts: [configVariable("DEPLOYER_PRIVATE_KEY")],
    },
    // Course ChainLab testnet (TA demo on 10/3). Copy the RPC URL from Canvas.
    chainlab: {
      type: "http",
      chainType: "l1",
      url: configVariable("CHAINLAB_RPC_URL"),
      accounts: [configVariable("DEPLOYER_PRIVATE_KEY")],
    },
  },
});
