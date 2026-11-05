import { buildModule } from "@nomicfoundation/hardhat-ignition/modules";

// npx hardhat ignition deploy ignition/modules/BacktestAnchor.ts --network sepolia
export default buildModule("BacktestAnchorModule", (m) => {
  const anchor = m.contract("BacktestAnchor");
  return { anchor };
});
