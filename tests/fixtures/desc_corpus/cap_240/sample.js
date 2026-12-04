// Resolves the shipping estimate for a cart by combining the carrier rate
// table with the destination zone and the selected service level. It falls
// back to a flat rate when no carrier quote is available within the timeout
// window, and it logs the fallback so the metrics dashboard can track how
// often it happens.
