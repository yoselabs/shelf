# Changelog

## 0.1.0

- Extract decoded document views, memoization, optimistic record transactions, memory and file stores, durable undo journals,
  recovery helpers and a reusable store contract. DocumentStore requires an explicit `verify=` setting and names its format
  collaborator `codec`. Named package exceptions share DocumentStoreError and retain their specific built-in families.
- Retain memo conversion failures as typed outcomes while keeping optional memo helpers' existing cache-miss results;
  return directory listings in sorted order.
