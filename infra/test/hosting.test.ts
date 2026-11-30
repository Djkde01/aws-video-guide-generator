// CloudFormation templates are untyped JSON, so these tests read them loosely.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { synthesize } from "./helpers.js";

const template = synthesize();
const resources = template.toJSON().Resources as Record<string, any>;

const distributions = Object.entries(resources).filter(([, r]) => r.Type === "AWS::CloudFront::Distribution");
const [distributionId, distribution] = distributions[0] ?? [];
const config = distribution?.Properties.DistributionConfig;
const siteBucketId: string | undefined = config?.Origins[0].DomainName["Fn::GetAtt"][0];

const operator = JSON.parse(readFileSync(new URL("../iam/video-guide-operator.json", import.meta.url), "utf8"))
  .Statement as { Effect: string; Action: string | string[]; Resource: string | string[] }[];
const list = (value: string | string[]) => (Array.isArray(value) ? value : [value]);

describe("AC-web-hosting", () => {
  it("serves the site through one CloudFront distribution over HTTPS", () => {
    expect(distributions).toHaveLength(1);
    expect(config.DefaultRootObject).toBe("index.html");
    expect(config.DefaultCacheBehavior.ViewerProtocolPolicy).toBe("redirect-to-https");
  });

  it("reads the site bucket with origin access control, never a public website endpoint", () => {
    expect(config.Origins).toHaveLength(1);
    expect(config.Origins[0].OriginAccessControlId).toBeDefined();
    expect(config.Origins[0].S3OriginConfig.OriginAccessIdentity).toBe("");
    const site = resources[siteBucketId as string];
    expect(site.Type).toBe("AWS::S3::Bucket");
    expect(site.Properties.WebsiteConfiguration).toBeUndefined();
  });

  it("blocks every kind of public access on the site bucket", () => {
    expect(resources[siteBucketId as string].Properties.PublicAccessBlockConfiguration).toEqual({
      BlockPublicAcls: true,
      BlockPublicPolicy: true,
      IgnorePublicAcls: true,
      RestrictPublicBuckets: true,
    });
  });

  it("lets only this distribution read the site bucket, and only over TLS", () => {
    const policy = Object.values(resources).find(
      (r) => r.Type === "AWS::S3::BucketPolicy" && r.Properties.Bucket.Ref === siteBucketId,
    );
    const statements = policy.Properties.PolicyDocument.Statement as any[];
    const allows = statements.filter((s) => s.Effect === "Allow");
    expect(allows).toHaveLength(1);
    expect(allows[0].Principal).toEqual({ Service: "cloudfront.amazonaws.com" });
    expect(list(allows[0].Action)).toEqual(["s3:GetObject"]);
    expect(JSON.stringify(allows[0].Condition)).toContain(distributionId as string);
    expect(JSON.stringify(statements)).toContain("aws:SecureTransport");
  });

  it("names the site address, bucket and distribution for the web deploy", () => {
    const outputs = template.toJSON().Outputs as Record<string, any>;
    expect(outputs.SiteUrl.Value["Fn::Join"][1]).toContainEqual({ "Fn::GetAtt": [distributionId, "DomainName"] });
    expect(outputs.SiteBucket.Value).toEqual({ Ref: siteBucketId });
    expect(outputs.SiteDistributionId.Value).toEqual({ Ref: distributionId });
  });

  it("lets the operator manage only this account's distributions and their access controls", () => {
    const cloudfront = operator.filter((s) => list(s.Action).some((a) => a.startsWith("cloudfront:")));
    const actions = cloudfront.flatMap((s) => list(s.Action));
    for (const needed of [
      "cloudfront:CreateDistribution",
      "cloudfront:UpdateDistribution",
      "cloudfront:DeleteDistribution",
      "cloudfront:CreateOriginAccessControl",
    ]) {
      expect(actions).toContain(needed);
    }
    expect(actions.filter((a) => a.includes("*"))).toEqual([]);
    for (const resource of cloudfront.flatMap((s) => list(s.Resource))) {
      expect(resource).toMatch(/^arn:aws:cloudfront::ACCOUNT_ID:(distribution|origin-access-control)\/\*$/);
    }
  });
});
