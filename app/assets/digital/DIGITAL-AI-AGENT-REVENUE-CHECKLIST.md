# AI Agent Revenue Checklist
## Package, Sell, Deliver, and Maintain a Real Automation Service

A practical guide for turning an AI-enabled workflow into a bounded, auditable service. The commercial value comes from a measurable customer outcome, not from attaching an AI label to a chatbot.

## 1. Select a narrow workflow

Good first candidates:
- Lead intake and qualification with human review.
- Support ticket classification and draft replies.
- Document extraction with validation.
- Appointment reminders and scheduling assistance.
- Internal knowledge search with source citations.
- Repetitive report preparation from approved data.

Avoid starting with:
- Autonomous movement of customer funds.
- Hiring, credit, medical, or legal decisions.
- Unsupervised account access or credential collection.
- High-impact actions without a human approval step.

- [ ] Identify the current workflow owner.
- [ ] Count weekly volume and handling time.
- [ ] Measure error and rework rates.
- [ ] Identify data sensitivity and access boundaries.
- [ ] Define the cost of failure.

## 2. Define measurable value

Baseline:
- Transactions per week.
- Minutes per transaction.
- Cost per human hour.
- Error rate.
- Time to resolution.
- Customer satisfaction.

Target:
- Reduce manual preparation time by [X]%.
- Reduce routing delay by [Y] hours.
- Improve completeness to [Z]% with human review.
- Keep false actions below a documented threshold.

Do not promise a saving until the baseline is measured.

## 3. Write the service scope

A service statement should specify:

| Area | Required definition |
|---|---|
| Inputs | Exact documents, events, and fields |
| Outputs | Exact report, action, or draft |
| Systems | Approved applications and APIs |
| Permissions | Read, write, and approval scopes |
| Human review | Which actions require approval |
| Failure | Retry, escalation, and fallback |
| Retention | What is stored and for how long |
| Support | Response hours and severity |
| Acceptance | Objective completion tests |

- [ ] Exclude out-of-scope work explicitly.
- [ ] Define a change-request process.
- [ ] Set a measurable acceptance criterion.
- [ ] Document customer dependencies.

## 4. Build with least privilege

- [ ] Use a dedicated service identity.
- [ ] Grant only required read/write permissions.
- [ ] Store secrets in a managed secret store.
- [ ] Never place credentials in prompts, logs, or source control.
- [ ] Validate inputs against a schema.
- [ ] Treat retrieved documents as untrusted data.
- [ ] Add idempotency to every write operation.
- [ ] Add audit logs for every sensitive action.
- [ ] Add rate limits and maximum spend controls.
- [ ] Provide a kill switch and rollback path.

## 5. Design the human approval boundary

Require explicit approval before:
- Sending money or initiating payouts.
- Signing or accepting a legal commitment.
- Deleting customer data.
- Publishing externally visible content.
- Changing production access or security settings.
- Sending customer communications with material consequences.

The agent may prepare a proposal, show the exact effect, and wait for the authorized person to approve.

## 6. Build a test suite

- [ ] Happy-path functional test.
- [ ] Empty and malformed input tests.
- [ ] Permission-denied tests.
- [ ] Duplicate event / idempotency test.
- [ ] Timeout and retry test.
- [ ] Partial failure and recovery test.
- [ ] Prompt injection and untrusted-document test.
- [ ] Data leakage test.
- [ ] Human approval bypass test.
- [ ] Load and latency test.
- [ ] Regression test after every prompt, model, or tool change.

## 7. Package the commercial offer

A simple three-part offer:

**Discovery**
- Workflow map.
- Baseline metrics.
- Data and permission review.
- Fixed deliverables and price.

**Implementation**
- Integration.
- Test environment.
- Acceptance tests.
- Training and handover.

**Managed operation**
- Monitoring.
- Error handling.
- Prompt and policy updates.
- Monthly performance report.
- Defined support SLA.

- [ ] Charge for an outcome and defined scope, not vague “AI access”.
- [ ] Include setup, hosting, API usage, maintenance, and support costs.
- [ ] Define usage limits and overage pricing.
- [ ] State what happens if a third-party API is unavailable.
- [ ] Use a written statement of work for material engagements.

## 8. Qualify a customer

Ask:
1. Which process is slow or error-prone?
2. How often does it happen?
3. Who owns the process?
4. What systems and data are involved?
5. What is the current cost?
6. What would count as a successful pilot?
7. Who approves access and budget?

Reject projects with no process owner, no data permission, no acceptance criteria, or no safe fallback.

## 9. Deliver and retain trust

- [ ] Run a pilot on representative but non-sensitive data.
- [ ] Obtain written acceptance.
- [ ] Monitor quality and cost.
- [ ] Review exceptions weekly.
- [ ] Provide a human escalation route.
- [ ] Keep a changelog and rollback version.
- [ ] Report measured outcomes, including failures.
- [ ] Renew only when value is demonstrated.

**Commercial rule:** sell a controlled workflow improvement with measurable evidence, not autonomous decision-making.
