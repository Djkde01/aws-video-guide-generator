// CloudFormation templates are untyped JSON, so these tests read them loosely.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { describe, expect, it } from "vitest";
import { synthesize } from "./helpers.js";

const template = synthesize();

describe("AC-infra-budget", () => {
  it("holds a monthly budget of the agreed limit that does not net out credits", () => {
    template.hasResourceProperties("AWS::Budgets::Budget", {
      Budget: {
        BudgetName: "VideoGuide-Spend",
        BudgetType: "COST",
        TimeUnit: "MONTHLY",
        BudgetLimit: { Amount: 50, Unit: "USD" },
        CostTypes: { IncludeCredit: false },
      },
    });
  });

  it("alerts on actual spend at 50 and 80 percent, by an address set at deploy time", () => {
    const budget = Object.values(template.findResources("AWS::Budgets::Budget"))[0];
    const alerts = budget.Properties.NotificationsWithSubscribers as Record<string, any>[];
    expect(alerts.map((alert) => alert.Notification.Threshold).sort()).toEqual([50, 80]);
    for (const alert of alerts) {
      expect(alert.Notification.NotificationType).toBe("ACTUAL");
      expect(alert.Subscribers[0].Address).toEqual({ Ref: "AlertEmail" });
    }
    expect(Object.keys(template.toJSON().Parameters)).toContain("AlertEmail");
    expect(JSON.stringify(template.toJSON().Parameters.AlertEmail)).not.toContain("@");
  });
});
