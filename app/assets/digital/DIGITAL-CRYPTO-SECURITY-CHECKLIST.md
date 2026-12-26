# Crypto Security Checklist
## Protect Your Assets — Practical Self-Custody Controls

A defensive checklist for individuals and small teams using wallets, exchanges, and blockchain applications. Work through it before funding a wallet, signing a transaction, or granting a token approval.

> Security guidance only. This is not investment advice. Never share a seed phrase, private key, password, or one-time code with anyone.

## 1. Secure the device first

- [ ] Install operating-system and browser security updates.
- [ ] Use a device lock with a strong PIN or passphrase.
- [ ] Enable full-disk encryption where available.
- [ ] Remove unknown browser extensions and remote-access tools.
- [ ] Install wallet applications only from the official vendor website or verified app store listing.
- [ ] Check the publisher name, package identity, and signature before installation.
- [ ] Use a separate browser profile for financial activity.
- [ ] Keep endpoint protection enabled.
- [ ] Do not install software sent by unsolicited support accounts.

## 2. Protect wallet recovery material

- [ ] Generate recovery material only inside the genuine wallet application or hardware device.
- [ ] Write the recovery phrase offline; do not photograph, screenshot, email, or cloud-sync it.
- [ ] Store backups in separate physically secure locations.
- [ ] Protect against fire, water, theft, and unauthorized access.
- [ ] Never type a recovery phrase into a website, support chat, form, or screen-sharing session.
- [ ] Never enter a recovery phrase because a pop-up claims your wallet is suspended.
- [ ] Test the recovery procedure with a small-value wallet before storing significant assets.
- [ ] Define who may access backups and under what documented emergency process.

## 3. Use hardware security for material balances

- [ ] Buy hardware wallets directly from the manufacturer or an authorized reseller.
- [ ] Reject devices with pre-written recovery phrases or unexpected tamper evidence.
- [ ] Initialize the device yourself.
- [ ] Verify addresses on the hardware device screen, not only on the computer.
- [ ] Keep firmware current using the official application.
- [ ] Use a separate low-value hot wallet for routine interactions.
- [ ] Keep long-term holdings away from experimental dApps and unknown contracts.

## 4. Verify every transaction

Before signing, inspect:

- [ ] Network / chain.
- [ ] Recipient address, character by character.
- [ ] Asset contract address, not only its ticker or logo.
- [ ] Amount and decimal precision.
- [ ] Network fee and maximum fee.
- [ ] Transaction purpose and expected result.
- [ ] Whether the transaction is a transfer, swap, bridge, contract call, or approval.
- [ ] Whether the destination is a known, independently verified address.

For material transfers:
1. Copy the destination from a trusted record.
2. Compare the first and last characters.
3. Verify the full address on a second trusted channel.
4. Send a small test transfer when appropriate.
5. Wait for the required confirmations.
6. Confirm receipt on the correct network explorer.

## 5. Control token approvals

- [ ] Read the spender contract address before approving.
- [ ] Prefer the smallest allowance required for the intended action.
- [ ] Avoid unlimited approvals unless there is a documented reason.
- [ ] Revoke unused approvals through a trusted wallet or explorer tool.
- [ ] Check approvals after using unfamiliar dApps.
- [ ] Do not sign messages whose purpose you cannot explain.
- [ ] Treat permit signatures and typed-data messages as security-sensitive transactions.

## 6. Defend against phishing and impersonation

- [ ] Bookmark official websites; do not use sponsored or unsolicited links for wallet access.
- [ ] Verify social handles and domains independently.
- [ ] Ignore direct messages offering recovery, refunds, airdrops, or urgent account fixes.
- [ ] Never share remote desktop access with support.
- [ ] Never approve a transaction to “verify” wallet ownership.
- [ ] Treat QR codes as links; inspect the destination before opening.
- [ ] Verify announcements through at least two official channels.
- [ ] Remember that a real-looking profile picture and follower count prove nothing.

## 7. Exchange account controls

- [ ] Use a unique password stored in a reputable password manager.
- [ ] Enable phishing-resistant MFA where supported.
- [ ] Secure the email account used for exchange recovery.
- [ ] Enable withdrawal address allowlisting and withdrawal delays if available.
- [ ] Review active sessions, API keys, and connected devices.
- [ ] Create API keys with the minimum required permissions.
- [ ] Disable withdrawal permission on trading or analytics API keys.
- [ ] Set IP restrictions when supported.
- [ ] Rotate or revoke keys after staff changes or suspected exposure.

## 8. Incident response

If a key, device, or account may be compromised:

1. Stop signing transactions.
2. Disconnect the affected wallet from dApps.
3. Use a clean device to secure email and exchange accounts.
4. Revoke exposed API keys and sessions.
5. Move remaining assets only to a newly created, trusted wallet after validating the recovery environment.
6. Preserve transaction IDs, timestamps, URLs, and screenshots that do not expose secrets.
7. Notify the relevant exchange or service through its official support channel.
8. Report theft to the appropriate local authority where required.
9. Do not pay “recovery agents” who promise guaranteed asset recovery.

## 9. Monthly security review

- [ ] Review wallet and exchange sessions.
- [ ] Review token approvals.
- [ ] Check API key permissions.
- [ ] Test backup accessibility without exposing the phrase.
- [ ] Update device and wallet software.
- [ ] Review withdrawal allowlists.
- [ ] Remove unused applications and extensions.
- [ ] Record incidents and corrective actions.

**Never compromise the recovery phrase.** Anyone who obtains it can generally control the wallet.
