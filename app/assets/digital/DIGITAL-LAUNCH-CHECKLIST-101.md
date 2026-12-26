# Global Digital Product Launch Checklist
## From Product Idea to Controlled Release

A field guide for launching a digital product without confusing activity with demand. Use this as a release plan, not as a promise of sales.

## Phase 1 — Validate the problem

- [ ] Describe the target customer in one specific sentence.
- [ ] Identify the expensive, urgent, or recurring problem.
- [ ] Record how the customer solves it today.
- [ ] Interview at least five target users before building a large product.
- [ ] Ask what they have already tried and what failed.
- [ ] Identify the budget owner and purchase trigger.
- [ ] Record exact phrases customers use to describe the problem.
- [ ] Reject ideas supported only by likes, polls, or compliments.

**Validation evidence:** interview notes, paid pilot, signed letter of intent, or repeatable purchase behaviour.

## Phase 2 — Define the offer

- [ ] Name the deliverable precisely.
- [ ] State what is included and excluded.
- [ ] Define the result the customer can reasonably expect.
- [ ] Define delivery format: download, access, service, or subscription.
- [ ] Set delivery time and support boundaries.
- [ ] Write eligibility and technical requirements.
- [ ] Define refund and cancellation conditions.
- [ ] Identify legal, privacy, licensing, and platform restrictions.

Offer template:

**For** [target user], **this product** provides [deliverable] so they can [practical result]. It includes [scope] and does not include [exclusions].

## Phase 3 — Build the minimum useful product

- [ ] Solve one high-value use case end-to-end.
- [ ] Remove features that do not support the core outcome.
- [ ] Write onboarding instructions.
- [ ] Add a worked example or sample output.
- [ ] Check every link and reference.
- [ ] Test the file on mobile and desktop.
- [ ] Check accessibility, contrast, headings, and reading order.
- [ ] Use original or properly licensed assets.
- [ ] Keep a version number and changelog.
- [ ] Ask a reviewer unfamiliar with the product to complete the task.

## Phase 4 — Price the product transparently

- [ ] Record direct creation and delivery costs.
- [ ] Include payment processing, currency conversion, taxes, and mandatory fees where applicable.
- [ ] Compare the price with the customer's alternative, not only competitor list prices.
- [ ] Define a minimum contribution margin.
- [ ] Test the price with target users.
- [ ] Avoid false scarcity and fabricated discounts.
- [ ] Show the final amount and currency before checkout.
- [ ] Record the approved price version.

## Phase 5 — Prepare the sales page

A clear product page answers:

- [ ] Who is it for?
- [ ] What problem does it address?
- [ ] What exactly will the buyer receive?
- [ ] What is the format and file size?
- [ ] How is it delivered?
- [ ] What are the requirements and exclusions?
- [ ] What support is included?
- [ ] What is the final price?
- [ ] What is the refund policy?
- [ ] Who operates the store and how can the customer contact support?

Do not publish:
- Unverified testimonials.
- Unsupported performance claims.
- Unlicensed images or copied course material.
- Supplier cost or confidential partner details.
- A product that cannot be delivered.

## Phase 6 — Test the purchase journey

- [ ] Open the store as a new customer.
- [ ] Change language and verify every key screen.
- [ ] Browse on a small mobile screen.
- [ ] Select a product and destination.
- [ ] Create an order twice with the same idempotency token; verify one order exists.
- [ ] Confirm the invoice uses the stored order amount.
- [ ] Verify payment callback authentication.
- [ ] Confirm partial payment does not mark the order paid.
- [ ] Confirm a duplicate callback does not create a second order or delivery.
- [ ] Confirm the purchased asset belongs to the order's customer.
- [ ] Verify support and refund instructions.

## Phase 7 — Prepare operations

- [ ] Assign an owner for product updates.
- [ ] Assign an owner for customer support.
- [ ] Document payment reconciliation.
- [ ] Document failed delivery recovery.
- [ ] Configure alerting for API errors and webhook failures.
- [ ] Back up the database and test restoration.
- [ ] Define incident severity and escalation.
- [ ] Keep production secrets outside source code.
- [ ] Use least-privilege access for staff and integrations.

## Phase 8 — Launch in controlled stages

1. Internal smoke test.
2. Small invited customer group.
3. Verify real payment settlement and delivery.
4. Review support contacts and refund cases.
5. Increase exposure only after the first cohort is reconciled.
6. Monitor conversion, refunds, failed delivery, and contribution.
7. Pause checkout automatically if payment verification or delivery health fails.

## First 72 hours

**Before launch**
- [ ] Verify catalog and rights.
- [ ] Verify final prices.
- [ ] Verify payment provider and webhook.
- [ ] Verify delivery assets.
- [ ] Verify backups and rollback.

**Launch day**
- [ ] Run a real low-value purchase only after explicit authorization.
- [ ] Reconcile the provider payment ID to the order.
- [ ] Confirm customer delivery.
- [ ] Capture operational metrics.

**After launch**
- [ ] Review all orders and exceptions.
- [ ] Reconcile settlement totals.
- [ ] Fix the highest-severity failure first.
- [ ] Do not scale traffic while critical controls are failing.

**Launch principle:** a smaller catalogue that is accurately priced and reliably delivered is better than a large catalogue that cannot fulfil orders.
