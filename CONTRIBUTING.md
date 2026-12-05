# Working on this repository

- **Branches.** Trunk-based. Create a short branch from `main` (`feat/order-cancel-endpoint`,
  `fix/payment-retry`) and merge it back within a day or two. `main` is always releasable.
- **Pull requests.** Every change to `main` goes through a pull request. The pipeline must be green,
  and one reviewer from the owning team must approve (see `CODEOWNERS`). Changes to `contracts/` also
  need a reviewer from each consuming team.
- **Contracts.** Never remove or rename a field in an event. Add fields freely. A breaking change is
  a new version (`order.placed.v2`) published next to the old one until consumers have moved.
- **Commits.** Small, with a message that says why the change was made.
- **Decisions.** Anything that is hard to reverse, such as a new tool, data store or pattern, gets a
  short ADR in `docs/adr/`.
- **Logs.** Use the shared JSON fields (`correlation_id`, `order_id`, `event_type`, `event_id`).
  Never log card data or full email addresses.
