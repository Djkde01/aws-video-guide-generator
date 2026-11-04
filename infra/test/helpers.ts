// CloudFormation templates are untyped JSON, so these tests read them loosely.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { App } from "aws-cdk-lib";
import { Template } from "aws-cdk-lib/assertions";
import { REGION, VideoGuideStack } from "../lib/video-guide-stack.js";

export function synthesize(context: Record<string, unknown> = {}): Template {
  const app = new App({ context });
  return Template.fromStack(new VideoGuideStack(app, "Test", { env: { region: REGION } }));
}

export interface Statement {
  Action: string | string[];
  Resource: unknown;
  Effect: string;
}

export function statements(template: Template): Statement[] {
  return Object.values(template.findResources("AWS::IAM::Policy")).flatMap(
    (policy) => policy.Properties.PolicyDocument.Statement as Statement[],
  );
}

export function functionsByHandler(template: Template): Record<string, Record<string, any>> {
  const functions = Object.values(template.findResources("AWS::Lambda::Function"))
    .map((resource) => resource.Properties as Record<string, any>)
    .filter((properties) => properties.ImageConfig);
  return Object.fromEntries(
    functions.map((properties) => [properties.ImageConfig.Command[0], properties]),
  );
}

export function definition(template: Template): Record<string, any> {
  const machines = Object.values(template.findResources("AWS::StepFunctions::StateMachine"));
  if (machines.length !== 1) throw new Error("Expected one state machine");
  const parts = machines[0].Properties.DefinitionString["Fn::Join"][1] as unknown[];
  const text = parts.map((part) => (typeof part === "string" ? part : "ARN")).join("");
  return JSON.parse(text);
}

export function tasks(states: Record<string, any>): [string, Record<string, any>][] {
  return Object.entries(states).flatMap(([name, state]) => {
    if (state.Type === "Task") return [[name, state] as [string, Record<string, any>]];
    const nested = state.ItemProcessor?.States ?? state.Iterator?.States;
    return nested ? tasks(nested) : [];
  });
}
