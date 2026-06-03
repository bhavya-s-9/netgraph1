---
title: Customer Notification Templates
source_type: runbook
slug: customer-notification-templates
version: 1.0
last_reviewed: 2026-05-27
applicable_intents: [customer_notify]
fault_categories: [Service]
authoritative: high
---

# Customer Notification Templates

## Templates per channel × language × severity

### Service impact — Email — English

```
Subject: Service impact notification — <CUSTOMER_NAME>

Dear <CUSTOMER_NAME> Operations team,

We're notifying you of a service impact affecting your <SERVICE_NAME> service.

Status: <STATUS>
Detected at: <DETECTED_AT_LOCAL>
Estimated time to resolution: <ETA>
Affected sites: <AFFECTED_SITES>

Our network operations team is actively working on resolution. No action is required from your side.

For status updates, contact your account manager or reply to this email.

Reference: <TICKET_ID>
```

### Service impact — SMS — English

```
[<OPERATOR>]: Service <SERVICE_ID> degraded since <START>. ETA <ETA>. Ref <TICKET_ID>. No action needed.
```

### SLA breach credit — Email — English

```
Subject: SLA credit applied — <SERVICE_NAME>

Dear <CUSTOMER_NAME>,

A service-level credit of EUR <CREDIT_AMOUNT> has been applied to your <SERVICE_NAME> account for the service degradation observed on <DATE>.

Breach window: <START> to <END>
Total downtime: <DOWNTIME_MIN> minutes
Credit calculation: <CALCULATION>

This credit will appear on your next invoice. For questions, please contact your account manager.

Reference: <CREDIT_ID>
```

## Localisation policy

- Auto-detect customer's preferred language from `customer.language`
- Fallback to English if translation unavailable
- Respect customer's `contact_methods` whitelist — don't send SMS to customers who opted out

## Suppression rules

- Don't send same notification more than once per Situation
- Suppress notifications during operator-declared maintenance window when customer was pre-notified
- Suppress between 22:00 and 06:00 site-local time for non-critical (`severity < high`) events

## Customer Ops Agent generates payload, BSS sink delivers

The Customer Ops Agent assembles the notification payload (template + variables + channel + language). The simulated BSS sink (`/sim/bss/notify`) records every notification with delivery status.
