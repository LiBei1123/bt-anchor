"""Long-only, fully invested risk allocation for a sample of asset returns."""
import numpy as np
import pandas as pd


def risk_shares(weights, covariance):
    """Return fractional contributions to portfolio variance."""
    marginal = covariance @ weights
    return weights * marginal / (weights @ marginal)


def allocations(returns):
    """Return allocation weights and ex-ante risk shares using sample covariance."""
    if len(returns) < 2 or returns.shape[1] < 1 or not np.isfinite(returns.to_numpy()).all():
        raise ValueError("Need at least two complete return observations")
    covariance = returns.cov().to_numpy()
    volatility = np.sqrt(np.diag(covariance))
    if np.any(volatility <= 0):
        raise ValueError("Every asset must have positive sample volatility")
    inverse = 1 / volatility
    inverse /= inverse.sum()
    count = len(inverse)
    budget = 1 / count

    # Solve min x'Σx/2 - sum(b_i log x_i) by cyclic coordinate descent.
    # Using correlation as the optimization matrix improves conditioning.
    correlation = covariance / np.outer(volatility, volatility)
    if np.linalg.eigvalsh(correlation).min() <= 1e-10:
        raise ValueError("ERC requires a positive definite correlation matrix")
    solution = np.ones(count)
    for _ in range(10000):
        for i in range(count):
            cross = correlation[i] @ solution - solution[i]
            discriminant = np.hypot(cross, 2 * np.sqrt(budget))
            solution[i] = (2 * budget / (discriminant + cross)
                           if cross >= 0 else (discriminant - cross) / 2)
        if np.max(np.abs(solution * (correlation @ solution) - budget)) < 1e-11:
            break
    else:
        raise RuntimeError("ERC failed to converge")
    erc = solution / volatility
    erc /= erc.sum()
    weights = pd.DataFrame({"equal": np.full(count, budget), "inverse_vol": inverse, "erc": erc},
                           index=returns.columns)
    shares = pd.DataFrame({name: risk_shares(weight.to_numpy(), covariance)
                           for name, weight in weights.items()}, index=returns.columns)
    return weights, shares
