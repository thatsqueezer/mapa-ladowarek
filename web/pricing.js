/**
 * Pricing engine: pure module (no DOM, no network, no Date.now()).
 *
 * Planned API (docs/PLAN.md §5):
 *   priceForPoint(point, current, adhocPrices, tariff, {now, interpretation, tariffsById})
 *   sessionCost(priceResult, {kwh, minutes, start_local})
 *   breakEvenKwhPerMonth(subscription, baseline, priceContext)
 *   rankTariffs(point, current, adhocPrices, tariffs, {kwh, minutes, userTariffIds, now})
 *
 * WP4 — to do.
 */
