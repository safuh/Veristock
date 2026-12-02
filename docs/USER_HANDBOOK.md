# Veristock One — User & Operations Handbook

**Presentation release:** 0.1.0 beta 2  
**Production workspace:** https://veristock-one-ul54.onrender.com/

## 1. Account and organization setup

1. Open the production workspace and choose **Create account**.
2. Register with an email address and a strong password. Sign in with the same credentials.
3. Choose **Create an organisation** to become its first **Client Administrator**, or use **Find your team → Request access** to ask an existing organisation to admit you.
4. An administrator can create invitations from **Team & access**. Because outbound email delivery is not configured, copy and securely send the one-time invitation link to the invitee.
5. Invitees accept the link and sign in. Existing users keep their current password.

An account is not the same as an organization membership. A user must have an active membership and an organization role before tenant data is available.

## 2. Roles and restrictions

| Role | Intended work | Key restrictions |
|---|---|---|
| Client Administrator | Organization setup, branches, catalogue, stock, staff, stocktakes, review and approval | Full authority inside its own organization; no access to other tenants |
| Client Manager | Day-to-day inventory, branch operations and stocktake management/counting | Cannot approve/reconcile their own submitted stocktake; branch-scoped unless explicitly granted branch-management authority |
| Client Reviewer | Review submitted stocktakes, approve/reject and inspect decisions | No inventory catalogue or stock-editing authority |
| Field Counter | Count assigned open stocktakes, save observations, attach evidence and submit rounds | Must be assigned to the stocktake's branch; cannot create stocktakes, see expected quantities, review/approve, or access other branches' stocktakes |
| Client Read-only | View permitted organization, branch, inventory and report information | Cannot create, edit, count, submit, or approve |

Role permissions are enforced by the API, not just by hiding buttons. Field counters are restricted to explicitly assigned active branches. An empty assignment list means no branch access.

## 3. Configure a working stocktake

1. Sign in as the Client Administrator.
2. Open **Branches** and create the organization's active locations.
3. Open **Inventory** and add catalogue items. Use unique SKUs/barcodes and the correct base unit (for example `EA`, `KG`, `L`).
4. Record opening balances for each item at each branch. Opening stock establishes the ledger baseline; do not use opening balances to correct an existing balance.
5. Open **Team & access**. Invite each stock taker with the **Field counter** role.
6. Once the member is active, select the branch and member under **Team & branch access**, then choose **Assign to branch**. Repeat for every permitted branch.
7. Under **Stocktaking**, choose the branch, enter a unique reference, and select **Start blind stocktake**. The expected stock position is snapshotted when the count opens.

A field counter can now sign in to the Veristock Field Android app or web workspace, refresh the open-stocktake list, and open the count assigned to their branch.

## 4. Field counting procedure

1. Confirm the organization and assigned branch.
2. Open the stocktake reference. The app displays the scoped item list without expected quantities (blind count).
3. Enter the physical quantity. Zero is a valid count; blank is not.
4. Save each item. The counter can resume later; their own saved observations are restored.
5. Use **Scan barcode** to locate an item in the current scope. A barcode outside the scope is rejected.
6. Attach a photo after saving a count when evidence is required.
7. Save every scoped item, including zero-count items, then choose **Submit count round**.

The app requires a live connection for count submission. Offline queueing is not enabled in this beta; do not assume an unsent offline count has been synchronized.

## 5. Review, rejection and reconciliation

1. A Client Administrator or Client Reviewer opens **Discrepancies / Submitted counts awaiting review**.
2. Inspect item counts, variances, shortage/surplus totals, evidence and decision history.
3. Approve only after independent review. Approval reconciles the approved variances to the stock ledger.
4. Reject with a reason code and an explanation of at least 10 characters when a recount is required. Rejection opens a new count round.
5. A counter cannot approve or decide their own submitted count. A reviewer should be a different person from the counter.

## 6. Other inventory operations

- **Catalogue:** create and maintain active inventory items and their SKUs, barcodes and base units.
- **Opening balances:** establish the starting on-hand quantity for an item/branch pair.
- **Adjustments:** record a reasoned correction; use the reversal workflow to reverse an eligible manual adjustment rather than deleting ledger history.
- **Sales:** posting a sale records corresponding stock-out movements.
- **Batches:** track lots/expiry information where enabled.
- **Procurement:** manage suppliers, requisitions, purchase orders, goods receipts and supplier returns where enabled for the organization's role.
- **Transfers:** transfer inventory between authorized branches with a traceable movement history.
- **Reports:** inspect tenant-scoped operational and inventory reporting available to the signed-in role.

## 7. Sign out and session safety

The web workspace has a visible **Sign out** control in the top bar on desktop and mobile. The Android field app has a labelled **Sign out** action in its top bar. Sign out revokes the refresh session and clears locally stored mobile credentials.

Never share passwords, access tokens, invitation tokens or screenshots containing them. Use a separate account for each person; do not share a field-counter login.

## 8. Troubleshooting before a live count

| Symptom | Check |
|---|---|
| Field counter sees no stocktakes | Confirm active organization membership, active branch, branch assignment and an open stocktake at that branch; tap refresh |
| Counter sees a stocktake but cannot open it | Verify that the counter is assigned to that stocktake's branch and has the Field Counter role |
| Stocktake contains no items | Add active catalogue items before creating a new stocktake; the scope is frozen at creation time |
| Cannot submit a count | Every scoped item, including zero quantities, must have a saved observation |
| Cannot approve a count | Use a Client Administrator or Client Reviewer who did not perform the count |
| Invitation email did not arrive | Email delivery is not configured in this release; copy and securely share the invitation link |
| App cannot connect | Check internet connectivity and the production service status at `/api/health/ready` |
| Password forgotten | Password-reset email delivery is not enabled in this beta; use an existing known credential or contact the platform operator for a controlled account recovery |

## 9. Presentation checklist

- [ ] Sign in as the demo/client administrator and verify the selected organization.
- [ ] Confirm sample branches, items and opening stock are present.
- [ ] Sign in as a field counter and confirm only its assigned branch's open stocktakes appear.
- [ ] Record and save a count for every item; attach evidence to at least one item.
- [ ] Submit the count and confirm it moves to the review queue.
- [ ] Sign in as a different reviewer and approve or reject the count.
- [ ] Verify the ledger/reconciliation outcome and decision history.
- [ ] Confirm read-only users cannot mutate stock and field counters cannot approve or access unassigned branches.
- [ ] Confirm the visible Sign out control works on mobile and desktop.

---

**Operational note:** Veristock One 0.1.0 is a beta presentation release. Exercise the workflow with the dedicated demo tenant and sample data; do not use sample records as live business records.