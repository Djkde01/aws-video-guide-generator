// The render's spend, recorded the way the Python steps record theirs
// (pipeline/src/video_guide/handlers/steps.py, step_ledger): an empty object at
// costs/<owner>/<step>/<random hex>/<USD>, so listing the keys is enough to add spend up.
import { randomUUID } from "node:crypto";

// Lambda on x86_64 in us-west-2, from the AWS Lambda pricing page on 2026-11-17.
export const USD_PER_GB_SECOND = 0.0000166667;
export const USD_PER_REQUEST = 0.0000002;

export class SpendLimitExceeded extends Error {
  // The workflow matches this name to stop without a retry.
  name = "SpendLimitExceeded";
}

/** USD for one invocation. Lambda bills every started millisecond at the configured memory. */
export const lambdaUsd = (billedMs, memoryMb) =>
  (memoryMb / 1024) * (Math.ceil(billedMs) / 1000) * USD_PER_GB_SECOND + USD_PER_REQUEST;

// Ten decimals hold any amount these prices produce; Python reads the key with Decimal.
const formatUsd = (usd) => usd.toFixed(10).replace(/0+$/, "").replace(/\.$/, "");

export const costKey = (ownerId, step, usd) =>
  `costs/${ownerId}/${step}/${randomUUID().replaceAll("-", "")}/${formatUsd(usd)}`;

/** Throws on a key without a finite amount: a NaN total would make guardSpend let any spend through. */
export const recordedUsd = (keys) =>
  keys.reduce((sum, key) => {
    const usd = Number(key.split("/").pop());
    if (!Number.isFinite(usd)) throw new Error(`The cost record ${key} holds no amount`);
    return sum + usd;
  }, 0);

/** Refuse before spending, like CostLedger.guarded in the Python steps. */
export const guardSpend = (spentUsd, estimatedUsd, limitUsd) => {
  if (spentUsd + estimatedUsd > limitUsd) {
    throw new SpendLimitExceeded(
      `${spentUsd} USD spent plus ${estimatedUsd} USD estimated passes the limit of ${limitUsd} USD`,
    );
  }
};
