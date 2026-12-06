# WeChat Startup Guidance Design

**Topic:** First-run guidance and validation flow for WeChat Official Account notification configuration

**Date:** 2026-04-09

## Background

The project now supports:

- internal work-order creation from alarms
- assignee management
- elevator-to-assignee binding
- WeChat push status fields on work orders

However, live WeChat delivery still depends on operator-provided configuration:

- `wechat_app_id`
- `wechat_app_secret`
- template ids
- assignee `openid`

Without guidance, implementers may not understand whether the system is:

- completely unconfigured
- configured but not validated
- blocked by missing assignee `openid`
- blocked by external WeChat API failure

## Goal

Provide a first-run guidance flow that:

1. detects when WeChat push is not configured
2. reminds operators from the home experience
3. routes them into a dedicated settings flow
4. shows configuration completeness and validation state separately
5. supports sending a test message to a selected assignee
6. records and surfaces the latest validation outcome

## Non-Goals

This round does not include:

- installer-time credential entry
- cloud secret management
- WeChat OAuth-based `openid` acquisition
- multi-account WeChat management
- enterprise identity sync

## Recommended UX Direction

Use a **home reminder plus settings-page guided configuration** pattern.

Why:

- it does not block initial system access
- it keeps WeChat configuration in one stable place
- it supports both first-time setup and later maintenance

## State Model

Treat WeChat readiness as two separate dimensions:

### 1. Configuration completeness

Configured only when all required fields are present:

- `wechat_enabled = true`
- `wechat_app_id`
- `wechat_app_secret`
- `wechat_template_id_trap`
- `wechat_template_id_door_block`

### 2. Validation outcome

Independent from completeness:

- `never`
- `success`
- `failed`

This distinction matters because “filled in” does not mean “actually works”.

## Home Reminder Behavior

On first or subsequent launches:

- if WeChat is not configured, show a visible but non-blocking reminder
- if it is configured but never validated, show a softer “please verify” reminder
- if validation failed recently, show the failure reason

The reminder should route users to the WeChat tab under Settings.

## Settings Page Guidance

The WeChat tab should become a guided section with:

- configuration status
- latest validation status
- missing fields list
- count of assignees with usable `openid`
- test message action

## Test Message Flow

The system should provide a dedicated test action:

1. operator clicks `发送测试消息`
2. if there are no assignees with `openid`, stop and explain why
3. otherwise choose an assignee target
4. backend attempts a test delivery
5. frontend displays clear success or failure feedback
6. backend stores the latest validation outcome

## Failure Interpretation Rules

The UI must help differentiate:

- WeChat not configured
- WeChat configured but unvalidated
- WeChat configured but no assignee `openid`
- WeChat configured and `openid` exists but API delivery failed

This is the main value of the guidance system.

## Backend Responsibilities

Add backend support for:

- WeChat configuration status endpoint
- test-message endpoint
- last validation result persistence

## Frontend Responsibilities

Add frontend support for:

- home reminder card
- WeChat status card in Settings
- assignee selection for test message
- clearer status messaging

## Acceptance Criteria

This feature is complete only when:

- unconfigured WeChat state is visibly detected
- operators can navigate directly to the relevant configuration page
- the system distinguishes configuration completeness from validation success
- test-message flow works with mocked success and mocked failure
- missing `openid` is reported clearly
- latest validation state is queryable and visible

## Repository Note

This workspace is not a Git repository, so the design can be saved locally but not committed from this directory.
